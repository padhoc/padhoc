// Applies the saved light/dark theme before the first paint so the console never flashes.
// Kept as a same-origin file (not inline) so it keeps working under a strict CSP.
(() => {
  let theme = "system";
  try {
    theme = window.localStorage.getItem("sealpod-theme") || "system";
  } catch (_) {
    /* storage may be blocked */
  }
  const dark =
    theme === "dark" || (theme !== "light" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  const root = document.documentElement;
  if (dark) root.classList.add("dark");
  root.style.colorScheme = dark ? "dark" : "light";
})();
