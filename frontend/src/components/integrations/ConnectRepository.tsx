import { useId, useRef, useState } from "react";
import { Lock } from "lucide-react";
import { api, errorMessage } from "../../api/client";
import { useDiscardGuard } from "../../hooks/useDiscardGuard";
import { useResource } from "../../hooks/useResource";
import { focusProblem } from "../../lib/focusProblem";
import { parentOf } from "../../lib/paths";
import { REPO_NAME, repoName } from "../../lib/repositories";
import { Drawer } from "../Drawer";
import { Select } from "../ui/Select";

const CLONE = "__clone__";
const SHOWN = 6;

type Props = {
  /** Names that are connected already. */
  connected: readonly string[];
  onClose: () => void;
  onDone: (message: string) => Promise<void>;
};

/** Choose a repository, and the folder agents work on it in. */
export function ConnectRepository({ connected, onClose, onDone }: Props) {
  const id = useId();
  const formRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const available = useResource(api.availableRepositories);
  const workspaces = useResource(api.listWorkspaces);
  const [typed, setTyped] = useState("");
  /** null until the person chooses: the suggestion may still fill it. */
  const [choice, setChoice] = useState<string | null>(null);
  const [suggested, setSuggested] = useState<{ repo: string; path: string } | null>(null);
  const [parent, setParent] = useState<string | null>(null);
  const [problem, setProblem] = useState<{ field: "repo" | "parent"; text: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [step, setStep] = useState<"cloning" | "connecting" | null>(null);

  const name = repoName(typed);
  const folders = workspaces.data ?? [];
  const usual = folders.find((folder) => folder.is_default) ?? folders[0];
  const cloneInto = parent ?? (usual ? parentOf(usual.path) : "");
  const isSuggested = suggested?.repo === name;
  const workspace = choice ?? (isSuggested ? suggested.path : "");
  const close = useDiscardGuard(typed !== "" || choice !== null, onClose, step !== null);

  const isTaken = (repo: string) =>
    connected.some((other) => other.toLowerCase() === repo.toLowerCase());
  const matches = (available.data ?? []).filter(
    ({ repo }) => repo.toLowerCase().includes(name.toLowerCase()) && !isTaken(repo),
  );
  const isPicked = matches.length === 1 && matches[0].repo === name;

  const choose = (text: string) => {
    setTyped(text);
    setProblem(null);
    setError(null);
    const repo = repoName(text);
    if (!REPO_NAME.test(repo)) return;
    api.suggestedWorkspace(repo).then(
      (path) => path && setSuggested({ repo, path }),
      () => {
        // Only a suggestion: the person can still pick the folder.
      },
    );
  };

  const pick = (repo: string) => {
    choose(repo);
    // The list closes, so the keyboard goes back to the field it belongs to.
    inputRef.current?.focus();
  };

  const fail = (field: "repo" | "parent", text: string) => {
    setProblem({ field, text });
    focusProblem(formRef.current);
  };

  const connect = async () => {
    if (!REPO_NAME.test(name)) return fail("repo", "Enter a repository as owner/name.");
    if (isTaken(name)) return fail("repo", `${name} is connected already.`);
    if (workspace === CLONE && !cloneInto.trim())
      return fail("parent", "Enter the folder to clone into.");
    setError(null);
    try {
      let path = workspace || null;
      if (workspace === CLONE) {
        setStep("cloning");
        path = (await api.cloneWorkspace({ repo: name, parent: cloneInto.trim() })).path;
        // Cloned: a second try after a failed connect must not clone again.
        await workspaces.reload();
        setChoice(path);
      }
      setStep("connecting");
      await api.connectRepository(name, path);
      await onDone(`Connected ${name}`);
    } catch (err) {
      setError(errorMessage(err));
      setStep(null);
    }
  };

  const repoProblem = problem?.field === "repo" ? problem.text : null;
  return (
    <Drawer
      isOpen
      title="Connect a repository"
      description="Agents then follow its rules, and finished tasks can become its pull requests."
      onClose={() => void close()}
      onSubmit={() => void connect()}
      footer={
        <>
          {error && (
            <p dir="auto" className="field__error drawer-error" role="alert">
              {error}
            </p>
          )}
          <button type="button" className="btn btn--ghost" onClick={() => void close()}>
            Cancel
          </button>
          <button
            type="submit"
            className="btn btn--primary"
            disabled={step !== null}
            aria-busy={step !== null}
          >
            {step === "cloning"
              ? "Cloning…"
              : step === "connecting"
                ? "Connecting…"
                : "Connect repository"}
          </button>
        </>
      }
    >
      <div ref={formRef} className="stack">
        <div className="field">
          <label className="field__label" htmlFor={`${id}-repo`}>
            Repository
          </label>
          <input
            ref={inputRef}
            id={`${id}-repo`}
            className="input mono"
            value={typed}
            placeholder="owner/name"
            autoComplete="off"
            spellCheck={false}
            aria-invalid={Boolean(repoProblem)}
            aria-describedby={`${id}-repo-hint${repoProblem ? ` ${id}-repo-error` : ""}`}
            onChange={(event) => choose(event.target.value)}
          />
          {repoProblem && (
            <span className="field__error" id={`${id}-repo-error`} role="alert">
              {repoProblem}
            </span>
          )}
          <span dir="auto" className="field__hint" id={`${id}-repo-hint`} role="status">
            {available.error && !available.data
              ? `Your repositories could not be listed (${available.error}) Type the name instead.`
              : available.data
                ? isTaken(name)
                  ? "Connected already."
                  : listHint(matches.length, available.data.length, name)
                : "Loading your repositories…"}
          </span>
          {matches.length > 0 && !isPicked && (
            <ul className="repo-options" aria-label="Repositories your account can reach">
              {matches.slice(0, SHOWN).map(({ repo, private: isPrivate }) => (
                <li key={repo}>
                  <button type="button" className="repo-option" onClick={() => pick(repo)}>
                    <span className="mono">{repo}</span>
                    {isPrivate && (
                      <span className="repo-option__tag">
                        <Lock size={12} aria-hidden /> Private
                      </span>
                    )}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="field">
          <label className="field__label" htmlFor={`${id}-ws`}>
            Folder on this machine
          </label>
          <Select
            id={`${id}-ws`}
            className="input"
            value={workspace}
            options={[
              { value: "", label: "None for now" },
              { value: CLONE, label: "Clone it into a new folder" },
              ...folders.map((folder) => ({ value: folder.path, label: folder.name })),
            ]}
            aria-describedby={`${id}-ws-hint`}
            onChange={setChoice}
          />
          <span dir="auto" className="field__hint" id={`${id}-ws-hint`}>
            {choice === null && isSuggested
              ? "This workspace is already a clone of it."
              : workspace
                ? "Tasks in this folder follow the repository’s rules."
                : "Without a folder agents can use its issues and pull requests, but not work in it."}
          </span>
        </div>
        {workspace === CLONE && (
          <div className="field">
            <label className="field__label" htmlFor={`${id}-parent`}>
              Put it inside
            </label>
            <input
              id={`${id}-parent`}
              className="input mono"
              value={cloneInto}
              aria-invalid={problem?.field === "parent"}
              aria-describedby={problem?.field === "parent" ? `${id}-parent-error` : undefined}
              onChange={(event) => {
                setParent(event.target.value);
                setProblem(null);
              }}
            />
            {problem?.field === "parent" && (
              <span dir="auto" className="field__error" id={`${id}-parent-error`} role="alert">
                {problem.text}
              </span>
            )}
          </div>
        )}
      </div>
    </Drawer>
  );
}

function listHint(found: number, all: number, name: string): string {
  if (all === 0) return "Your account reaches no repository yet. You can still type a name.";
  if (found === 0) return "Not in your list. You can still connect it by its full name.";
  if (found > SHOWN) return `${SHOWN} of ${found} shown. Type to narrow them down.`;
  return name ? "" : "Choose one, or type a name.";
}
