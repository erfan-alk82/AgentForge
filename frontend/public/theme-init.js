// Apply the saved theme before first paint. See src/hooks/useTheme.ts (same storage key).
try {
  var theme = localStorage.getItem("agentforge.theme");
  if (theme === "light" || theme === "dark") document.documentElement.dataset.theme = theme;
} catch (e) {
  // Storage unavailable: follow the system theme.
}
if (!("agentForgeNative" in window)) document.documentElement.dataset.web = "";
