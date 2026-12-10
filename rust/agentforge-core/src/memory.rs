//! Memory index: ranks memory items for a query (text terms, file paths, links).
//!
//! A port of `agentforge/memory/index.py` (`PythonMemoryIndex`), which documents
//! the scoring rules. Both engines must give the same results: arithmetic is
//! done in the same order, and ties are broken the same way (by id string), so
//! the parity tests in `backend/tests/test_memory_index.py` can compare them.
//!
//! Ids and terms are interned to `u32`, so postings and links are small and
//! queries don't hash strings in their inner loops.

use std::cmp::Ordering;
use std::collections::{HashMap, HashSet};

const K1: f64 = 1.2;
const B: f64 = 0.75;
const HOP_DECAY: f64 = 0.5;
const SEED_LIMIT: usize = 200;
const HALF_LIFE_DAYS: f64 = 90.0;
const RECENCY_FLOOR: f64 = 0.25;
const SECONDS_PER_DAY: f64 = 86_400.0;
const PATH_EXACT: f64 = 1.0;
const PATH_IN_FOLDER: f64 = 0.8;
const PATH_FOLDER_QUERY: f64 = 0.6;
const PATH_SAME_FOLDER: f64 = 0.3;

/// One item as the index sees it.
#[derive(Debug, Clone)]
pub struct Entry {
    pub terms: Vec<String>,
    pub paths: Vec<String>,
    pub kind: String,
    pub confidence: f64,
    /// Last update, unix seconds.
    pub updated: f64,
    /// Whether agents may see it (active or disputed).
    pub recallable: bool,
}

/// A ranked result, with what made it match.
#[derive(Debug, Clone, PartialEq)]
pub struct Hit {
    pub id: String,
    pub score: f64,
    /// Query terms the item contains, sorted.
    pub terms: Vec<String>,
    /// The item path that matched a query path.
    pub path: Option<String>,
    /// The item it was reached from over a link, and the link kind.
    pub via: Option<String>,
    pub via_kind: Option<String>,
    pub hops: u32,
}

/// Query parameters; see `PythonMemoryIndex.query`.
#[derive(Debug, Clone)]
pub struct Query<'a> {
    pub terms: &'a [String],
    pub paths: &'a [String],
    pub now: f64,
    pub limit: usize,
    pub hops: u32,
    pub kinds: Option<&'a [String]>,
}

struct Stored {
    /// Distinct term ids with their counts.
    counts: Vec<(u32, u32)>,
    len: usize,
    paths: Vec<String>,
    kind: String,
    confidence: f64,
    updated: f64,
    recallable: bool,
}

type Direct<'q> = (
    HashMap<u32, f64>,
    HashMap<u32, Vec<&'q String>>,
    HashMap<u32, &'q str>,
);

#[derive(Default)]
pub struct MemoryIndex {
    ids: Vec<String>,
    id_of: HashMap<String, u32>,
    entries: Vec<Option<Stored>>,
    count: usize,
    term_of: HashMap<String, u32>,
    /// Per term id: item id -> term frequency.
    postings: Vec<HashMap<u32, u32>>,
    total_len: usize,
    by_path: HashMap<String, HashSet<u32>>,
    /// Folder -> item paths directly in it, for "same folder" matches.
    by_parent: HashMap<String, HashSet<String>>,
    kinds: Vec<String>,
    kind_of: HashMap<String, u32>,
    /// Undirected links: item -> (other item, link kind).
    adjacency: HashMap<u32, HashSet<(u32, u32)>>,
}

/// The folder of a path with a trailing '/', or "" at the top level.
pub fn parent(path: &str) -> &str {
    let trimmed = path.trim_end_matches('/');
    match trimmed.rfind('/') {
        Some(i) => &path[..=i],
        None => "",
    }
}

pub fn path_score(query: &str, item: &str) -> f64 {
    if query == item {
        return PATH_EXACT;
    }
    if item.ends_with('/') && query.starts_with(item) {
        return PATH_IN_FOLDER;
    }
    if query.ends_with('/') && item.starts_with(query) {
        return PATH_FOLDER_QUERY;
    }
    if !query.ends_with('/') && !item.ends_with('/') {
        let folder = parent(query);
        if !folder.is_empty() && folder == parent(item) {
            return PATH_SAME_FOLDER;
        }
    }
    0.0
}

fn recency(updated: f64, now: f64) -> f64 {
    let age_days = (now - updated).max(0.0) / SECONDS_PER_DAY;
    RECENCY_FLOOR + (1.0 - RECENCY_FLOOR) * 0.5_f64.powf(age_days / HALF_LIFE_DAYS)
}

/// High score first, then id: the order of every ranked list.
fn by_score_then_id(a: (f64, &str), b: (f64, &str)) -> Ordering {
    b.0.total_cmp(&a.0).then_with(|| a.1.cmp(b.1))
}

impl MemoryIndex {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn len(&self) -> usize {
        self.count
    }

    pub fn is_empty(&self) -> bool {
        self.count == 0
    }

    fn intern_id(&mut self, id: &str) -> u32 {
        if let Some(&n) = self.id_of.get(id) {
            return n;
        }
        let n = self.ids.len() as u32;
        self.ids.push(id.to_owned());
        self.id_of.insert(id.to_owned(), n);
        self.entries.push(None);
        n
    }

    fn intern_term(&mut self, term: &str) -> u32 {
        if let Some(&n) = self.term_of.get(term) {
            return n;
        }
        let n = self.postings.len() as u32;
        self.term_of.insert(term.to_owned(), n);
        self.postings.push(HashMap::new());
        n
    }

    fn intern_kind(&mut self, kind: &str) -> u32 {
        if let Some(&n) = self.kind_of.get(kind) {
            return n;
        }
        let n = self.kinds.len() as u32;
        self.kinds.push(kind.to_owned());
        self.kind_of.insert(kind.to_owned(), n);
        n
    }

    pub fn upsert(&mut self, id: &str, entry: Entry) {
        let n = self.intern_id(id);
        self.drop_entry(n);
        let mut counts: Vec<(u32, u32)> = Vec::new();
        for term in &entry.terms {
            let t = self.intern_term(term);
            match counts.iter_mut().find(|(seen, _)| *seen == t) {
                Some((_, count)) => *count += 1,
                None => counts.push((t, 1)),
            }
        }
        for &(t, count) in &counts {
            self.postings[t as usize].insert(n, count);
        }
        for path in &entry.paths {
            self.by_path.entry(path.clone()).or_default().insert(n);
            self.by_parent
                .entry(parent(path).to_owned())
                .or_default()
                .insert(path.clone());
        }
        self.total_len += entry.terms.len();
        self.count += 1;
        self.entries[n as usize] = Some(Stored {
            counts,
            len: entry.terms.len(),
            paths: entry.paths,
            kind: entry.kind,
            confidence: entry.confidence,
            updated: entry.updated,
            recallable: entry.recallable,
        });
    }

    /// Removes an item and its links.
    pub fn remove(&mut self, id: &str) {
        let Some(&n) = self.id_of.get(id) else {
            return;
        };
        self.drop_entry(n);
        if let Some(links) = self.adjacency.remove(&n) {
            for (other, kind) in links {
                if let Some(back) = self.adjacency.get_mut(&other) {
                    back.remove(&(n, kind));
                }
            }
        }
    }

    /// Removes an item's terms and paths, keeping its links (for updates).
    fn drop_entry(&mut self, n: u32) {
        let Some(stored) = self.entries[n as usize].take() else {
            return;
        };
        self.count -= 1;
        self.total_len -= stored.len;
        for (t, _) in stored.counts {
            self.postings[t as usize].remove(&n);
        }
        for path in &stored.paths {
            let Some(ids) = self.by_path.get_mut(path) else {
                continue;
            };
            ids.remove(&n);
            if ids.is_empty() {
                self.by_path.remove(path);
                let folder = parent(path);
                if let Some(siblings) = self.by_parent.get_mut(folder) {
                    siblings.remove(path);
                    if siblings.is_empty() {
                        self.by_parent.remove(folder);
                    }
                }
            }
        }
    }

    pub fn link(&mut self, src: &str, dst: &str, kind: &str) {
        if src == dst {
            return;
        }
        let (a, b, k) = (
            self.intern_id(src),
            self.intern_id(dst),
            self.intern_kind(kind),
        );
        self.adjacency.entry(a).or_default().insert((b, k));
        self.adjacency.entry(b).or_default().insert((a, k));
    }

    pub fn unlink(&mut self, src: &str, dst: &str, kind: &str) {
        let (Some(&a), Some(&b), Some(&k)) = (
            self.id_of.get(src),
            self.id_of.get(dst),
            self.kind_of.get(kind),
        ) else {
            return;
        };
        if let Some(links) = self.adjacency.get_mut(&a) {
            links.remove(&(b, k));
        }
        if let Some(links) = self.adjacency.get_mut(&b) {
            links.remove(&(a, k));
        }
    }

    fn stored(&self, n: u32) -> Option<&Stored> {
        self.entries[n as usize].as_ref()
    }

    fn id(&self, n: u32) -> &str {
        &self.ids[n as usize]
    }

    pub fn query(&self, q: &Query<'_>) -> Vec<Hit> {
        let mut terms: Vec<&String> = q.terms.iter().collect();
        terms.sort();
        terms.dedup();
        let (direct, matched, by_path) = self.direct(&terms, q.paths);
        let (relevance, via) = self.spread(&direct, q.hops);

        let wanted: Option<HashSet<&str>> = q
            .kinds
            .map(|kinds| kinds.iter().map(String::as_str).collect());
        let mut hits: Vec<(f64, u32)> = Vec::new();
        for (&n, &value) in &relevance {
            let Some(stored) = self.stored(n) else {
                continue;
            };
            if wanted
                .as_ref()
                .is_some_and(|w| !w.contains(stored.kind.as_str()))
            {
                continue;
            }
            let score = value * (0.5 + 0.5 * stored.confidence) * recency(stored.updated, q.now);
            if score > 0.0 {
                hits.push((score, n));
            }
        }
        let cmp = |a: &(f64, u32), b: &(f64, u32)| {
            by_score_then_id((a.0, self.id(a.1)), (b.0, self.id(b.1)))
        };
        if q.limit > 0 && hits.len() > q.limit {
            hits.select_nth_unstable_by(q.limit - 1, cmp);
        }
        hits.truncate(q.limit);
        hits.sort_by(cmp);
        hits.into_iter()
            .map(|(score, n)| {
                let link = via.get(&n);
                Hit {
                    id: self.id(n).to_owned(),
                    score,
                    terms: matched
                        .get(&n)
                        .map(|found| found.iter().map(|t| (*t).clone()).collect())
                        .unwrap_or_default(),
                    path: by_path.get(&n).map(|p| (*p).to_owned()),
                    via: link.map(|l| self.id(l.0).to_owned()),
                    via_kind: link.map(|l| self.kinds[l.1 as usize].clone()),
                    hops: link.map_or(0, |l| l.2),
                }
            })
            .collect()
    }

    /// Step 4: the best direct items spread relevance over links, halving per hop.
    #[allow(clippy::type_complexity)]
    fn spread(
        &self,
        direct: &HashMap<u32, f64>,
        hops: u32,
    ) -> (HashMap<u32, f64>, HashMap<u32, (u32, u32, u32)>) {
        let mut relevance = direct.clone();
        let mut via: HashMap<u32, (u32, u32, u32)> = HashMap::new();
        let mut frontier: Vec<u32> = direct.keys().copied().collect();
        if frontier.len() > SEED_LIMIT {
            frontier.select_nth_unstable_by(SEED_LIMIT - 1, |a, b| {
                by_score_then_id((direct[a], self.id(*a)), (direct[b], self.id(*b)))
            });
            frontier.truncate(SEED_LIMIT);
        }
        self.sort_by_id(&mut frontier);
        for hop in 1..=hops {
            let mut reached: HashSet<u32> = HashSet::new();
            for &node in &frontier {
                let carried = relevance[&node] * HOP_DECAY;
                let Some(links) = self.adjacency.get(&node) else {
                    continue;
                };
                let mut neighbours: Vec<(u32, u32)> = links.iter().copied().collect();
                neighbours.sort_by(|a, b| {
                    (self.id(a.0), &self.kinds[a.1 as usize])
                        .cmp(&(self.id(b.0), &self.kinds[b.1 as usize]))
                });
                for (other, kind) in neighbours {
                    if !self.stored(other).is_some_and(|s| s.recallable) {
                        continue;
                    }
                    if carried > relevance.get(&other).copied().unwrap_or(0.0) {
                        relevance.insert(other, carried);
                        via.insert(other, (node, kind, hop));
                        reached.insert(other);
                    }
                }
            }
            frontier = reached.into_iter().collect();
            self.sort_by_id(&mut frontier);
        }
        (relevance, via)
    }

    fn sort_by_id(&self, nodes: &mut [u32]) {
        nodes.sort_by(|a, b| self.id(*a).cmp(self.id(*b)));
    }

    /// Steps 1-3: text and path relevance of recallable items.
    fn direct<'q>(&'q self, terms: &[&'q String], paths: &'q [String]) -> Direct<'q> {
        let mut text: HashMap<u32, f64> = HashMap::new();
        let mut matched: HashMap<u32, Vec<&String>> = HashMap::new();
        if self.count > 0 && !terms.is_empty() {
            let count = self.count as f64;
            let average = self.total_len as f64 / count;
            for &term in terms {
                let Some(&t) = self.term_of.get(term) else {
                    continue;
                };
                let postings = &self.postings[t as usize];
                if postings.is_empty() {
                    continue;
                }
                let df = postings.len() as f64;
                let idf = (1.0 + (count - df + 0.5) / (df + 0.5)).ln();
                for (&n, &tf) in postings {
                    let length = self.stored(n).map_or(0, |s| s.len) as f64;
                    let tf = tf as f64;
                    let norm = tf + K1 * (1.0 - B + B * length / average);
                    *text.entry(n).or_insert(0.0) += idf * tf * (K1 + 1.0) / norm;
                    matched.entry(n).or_default().push(term);
                }
            }
        }
        let mut best_path: HashMap<u32, (f64, &str)> = HashMap::new();
        for item_path in self.path_candidates(paths) {
            let score = paths
                .iter()
                .map(|q| path_score(q, item_path))
                .fold(0.0_f64, f64::max);
            if score <= 0.0 {
                continue;
            }
            for &n in &self.by_path[item_path] {
                let better = match best_path.get(&n) {
                    None => true,
                    Some(&(current, path)) => {
                        score > current || (score == current && item_path < path)
                    }
                };
                if better {
                    best_path.insert(n, (score, item_path));
                }
            }
        }
        let mut direct: HashMap<u32, f64> = HashMap::new();
        let candidates: HashSet<u32> = text.keys().chain(best_path.keys()).copied().collect();
        for n in candidates {
            if !self.stored(n).is_some_and(|s| s.recallable) {
                continue;
            }
            let s = text.get(&n).copied().unwrap_or(0.0);
            let text_part = if s > 0.0 { s / (s + 1.0) } else { 0.0 };
            let value = text_part + best_path.get(&n).map_or(0.0, |b| b.0);
            if value > 0.0 {
                direct.insert(n, value);
            }
        }
        let by_path = best_path.into_iter().map(|(n, (_, p))| (n, p)).collect();
        (direct, matched, by_path)
    }

    /// Item paths that can score for these query paths (see `path_score`).
    fn path_candidates(&self, paths: &[String]) -> HashSet<&str> {
        let mut found: HashSet<&str> = HashSet::new();
        for query in paths {
            if let Some((key, _)) = self.by_path.get_key_value(query.as_str()) {
                found.insert(key);
            }
            let mut folder = parent(query);
            while !folder.is_empty() {
                if let Some((key, _)) = self.by_path.get_key_value(folder) {
                    found.insert(key);
                }
                folder = parent(folder);
            }
            if query.ends_with('/') {
                found.extend(
                    self.by_path
                        .keys()
                        .filter(|p| p.starts_with(query.as_str()))
                        .map(String::as_str),
                );
            } else if let Some(siblings) = self.by_parent.get(parent(query)) {
                found.extend(siblings.iter().map(String::as_str));
            }
        }
        found
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const NOW: f64 = 1_800_000_000.0;

    fn entry(terms: &[&str], paths: &[&str], kind: &str) -> Entry {
        Entry {
            terms: terms.iter().map(|t| t.to_string()).collect(),
            paths: paths.iter().map(|p| p.to_string()).collect(),
            kind: kind.to_string(),
            confidence: 1.0,
            updated: NOW,
            recallable: true,
        }
    }

    fn run(index: &MemoryIndex, terms: &[&str], paths: &[&str], hops: u32) -> Vec<Hit> {
        let terms: Vec<String> = terms.iter().map(|t| t.to_string()).collect();
        let paths: Vec<String> = paths.iter().map(|p| p.to_string()).collect();
        index.query(&Query {
            terms: &terms,
            paths: &paths,
            now: NOW,
            limit: 10,
            hops,
            kinds: None,
        })
    }

    fn ids(hits: &[Hit]) -> Vec<&str> {
        hits.iter().map(|h| h.id.as_str()).collect()
    }

    #[test]
    fn parents_and_path_scores() {
        assert_eq!(parent("src/api/auth.py"), "src/api/");
        assert_eq!(parent("src/api/"), "src/");
        assert_eq!(parent("readme.md"), "");
        assert_eq!(path_score("src/a.py", "src/a.py"), 1.0);
        assert_eq!(path_score("src/a.py", "src/"), 0.8);
        assert_eq!(path_score("src/", "src/a.py"), 0.6);
        assert_eq!(path_score("src/a.py", "src/b.py"), 0.3);
        assert_eq!(path_score("a.py", "b.py"), 0.0);
    }

    #[test]
    fn ranks_by_text_paths_and_links() {
        let mut index = MemoryIndex::new();
        index.upsert(
            "a",
            entry(&["jwt", "jwt", "auth"], &["src/auth.py"], "decision"),
        );
        index.upsert("b", entry(&["cookie"], &[], "fact"));
        index.upsert("c", entry(&["log"], &["src/log.py"], "fact"));
        index.link("a", "b", "decided_by");

        let hits = run(&index, &["jwt"], &[], 2);
        assert_eq!(ids(&hits), ["a", "b"]);
        assert_eq!(hits[1].via.as_deref(), Some("a"));
        assert_eq!(hits[1].hops, 1);
        assert!((hits[1].score - hits[0].score / 2.0).abs() < 1e-12);

        let by_file = run(&index, &[], &["src/auth.py"], 0);
        assert_eq!(ids(&by_file), ["a", "c"]);
        assert_eq!(by_file[1].path.as_deref(), Some("src/log.py"));
    }

    #[test]
    fn updates_and_removals_clean_up() {
        let mut index = MemoryIndex::new();
        index.upsert("a", entry(&["redis"], &["src/a.py"], "fact"));
        index.upsert("b", entry(&["redis"], &[], "fact"));
        index.link("a", "b", "relates_to");
        index.upsert("a", entry(&["memcached"], &["src/a.py"], "fact"));
        assert_eq!(index.len(), 2);
        assert_eq!(ids(&run(&index, &["memcached"], &[], 1)), ["a", "b"]);
        index.unlink("a", "b", "relates_to");
        assert_eq!(ids(&run(&index, &["memcached"], &[], 1)), ["a"]);
        index.remove("a");
        assert_eq!(index.len(), 1);
        assert!(run(&index, &["memcached"], &["src/a.py"], 1).is_empty());
        assert!(index.by_parent.is_empty());
    }

    #[test]
    fn hidden_items_and_kinds_are_filtered() {
        let mut index = MemoryIndex::new();
        let mut hidden = entry(&["deploy"], &[], "fact");
        hidden.recallable = false;
        index.upsert("hidden", hidden);
        index.upsert("rule", entry(&["deploy"], &[], "decision"));
        index.upsert("note", entry(&["deploy"], &[], "fact"));
        let terms = vec!["deploy".to_string()];
        let kinds = vec!["decision".to_string()];
        let hits = index.query(&Query {
            terms: &terms,
            paths: &[],
            now: NOW,
            limit: 10,
            hops: 2,
            kinds: Some(&kinds),
        });
        assert_eq!(ids(&hits), ["rule"]);
        assert_eq!(ids(&run(&index, &["deploy"], &[], 0)), ["note", "rule"]);
    }
}
