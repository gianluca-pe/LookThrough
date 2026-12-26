// Only replace the backup panel. Keep unsaved Settings inputs and focus intact.
(async () => {
  const panel = document.getElementById("backup-status");
  const link = document.getElementById("check-backups");
  if (!panel || !link) return;
  const pending = document.createElement("p");
  pending.id = "backup-pending";
  pending.textContent = "Checking backups… You can keep working.";
  panel.replaceChildren(pending);
  try {
    const response = await fetch(link.href, {headers: {"X-Backup-Panel": "1"}});
    if (!response.ok || response.redirected) throw new Error();
    panel.innerHTML = await response.text();
  } catch {
    pending.textContent = "Could not check backups.";
    panel.append(link);
  }
})();
