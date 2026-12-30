import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Database, Key, Moon, Plus, RefreshCw, RotateCw, Settings, Sun } from "lucide-react";
import { formatApiErrorDetail, getToken } from "../services/api";
import { GlassModal, useToast } from "../components/glass";
import { useTheme } from "../theme/ThemeProvider";

export function SettingsPage() {
  const { theme, setTheme } = useTheme();
  const { pushToast } = useToast();
  const [secrets, setSecrets] = useState<any[]>([]);
  const [backups, setBackups] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Add Secret Modal
  const [secretOpen, setSecretOpen] = useState(false);
  const [secName, setSecName] = useState("");
  const [secType, setSecType] = useState("api_token");
  const [secValue, setSecValue] = useState("");

  // Rotate Secret Modal
  const [rotateTarget, setRotateTarget] = useState<any | null>(null);
  const [rotateValue, setRotateValue] = useState("");

  const apiFetch = async (url: string, opts: RequestInit = {}) => {
    const token = getToken();
    const res = await fetch(url, {
      ...opts,
      headers: {
        "Content-Type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(formatApiErrorDetail(err, res.statusText || "Request failed"));
    }
    if (res.status === 204 || res.status === 205) return null;
    const text = await res.text();
    return text ? JSON.parse(text) : null;
  };

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [s, b] = await Promise.all([apiFetch("/api/secrets"), apiFetch("/api/backups")]);
      setSecrets(s);
      setBackups(b);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load settings");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="p-2.5 rounded-xl bg-blue-500/15 border border-blue-500/30 text-blue-700 dark:text-blue-400">
            <Settings size={20} />
          </div>
          <div>
            <h1 className="text-lg font-bold text-nx-text">System Settings, Secrets &amp; Backups</h1>
            <p className="text-xs text-nx-muted">
              Fernet-encrypted secrets vault and SHA-256 verified SQLite backups.
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={loadAll}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-nx-chip text-nx-secondary text-xs border border-nx cursor-pointer"
        >
          <RefreshCw size={13} className={loading ? "animate-spin" : ""} /> Refresh
        </button>
      </div>

      {error && (
        <div role="alert" className="nx-badge-error p-3 rounded-xl border text-xs">
          {error}
        </div>
      )}

      <div className="p-4 rounded-xl bg-nx-surface border border-nx flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h3 className="text-xs font-semibold text-nx-text">Appearance &amp; Theme</h3>
          <p className="text-[11px] text-nx-muted mt-0.5">
            Switch between Dark Aurora Glass and Light mode. Saved automatically in this browser.
          </p>
        </div>
        <div className="inline-flex items-center gap-1.5 p-1 rounded-xl bg-nx-subtle border border-nx shrink-0">
          <button
            type="button"
            onClick={() => setTheme("dark")}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-all cursor-pointer ${
              theme === "dark" ? "glass-pill-active text-white" : "text-nx-muted hover:text-nx-text"
            }`}
          >
            <Moon size={13} /> Dark
          </button>
          <button
            type="button"
            onClick={() => setTheme("light")}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-all cursor-pointer ${
              theme === "light" ? "glass-pill-active text-white" : "text-nx-muted hover:text-nx-text"
            }`}
          >
            <Sun size={13} /> Light
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="p-4 rounded-xl bg-nx-surface border border-nx space-y-3">
          <div className="flex justify-between items-center">
            <h3 className="text-xs font-semibold text-nx-text flex items-center gap-1.5">
              <Key size={14} className="text-amber-700 dark:text-amber-400" /> Encrypted Secrets Vault ({secrets.length})
            </h3>
            <button
              type="button"
              onClick={() => {
                setSecName("");
                setSecType("api_token");
                setSecValue("");
                setSecretOpen(true);
              }}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-blue-600 hover:bg-blue-500 text-white text-[11px] cursor-pointer"
            >
              <Plus size={12} /> Add Secret
            </button>
          </div>
          {secrets.length === 0 ? (
            <div className="py-6 text-center text-xs text-nx-muted">
              {loading ? "Loading secrets..." : "No encrypted secrets stored yet."}
            </div>
          ) : (
            secrets.map((s) => (
              <div key={s.id} className="p-2.5 rounded-lg bg-nx-subtle border border-nx text-xs flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <div className="font-semibold text-nx-text truncate">{s.name}</div>
                  <div className="text-[11px] text-nx-muted">{s.secret_type} • [ENCRYPTED]</div>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setRotateTarget(s);
                    setRotateValue("");
                  }}
                  className="inline-flex items-center gap-1 px-2 py-1 rounded bg-nx-chip border border-nx text-[11px] text-nx-secondary hover:text-nx-text cursor-pointer"
                >
                  <RotateCw size={11} /> Rotate
                </button>
              </div>
            ))
          )}
        </div>

        <div className="p-4 rounded-xl bg-nx-surface border border-nx space-y-3">
          <div className="flex justify-between items-center">
            <h3 className="text-xs font-semibold text-nx-text flex items-center gap-1.5">
              <Database size={14} className="text-emerald-700 dark:text-emerald-400" /> Database Backups ({backups.length})
            </h3>
            <button
              type="button"
              disabled={busy}
              onClick={async () => {
                setBusy(true);
                setError(null);
                try {
                  await apiFetch("/api/backups", { method: "POST" });
                  pushToast("Database backup created", "success");
                  await loadAll();
                } catch (err) {
                  setError(err instanceof Error ? err.message : "Failed to create backup");
                } finally {
                  setBusy(false);
                }
              }}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-emerald-600 hover:bg-emerald-500 text-white text-[11px] disabled:opacity-50 cursor-pointer"
            >
              <Plus size={12} /> Create Backup
            </button>
          </div>
          {backups.length === 0 ? (
            <div className="py-6 text-center text-xs text-nx-muted">
              {loading ? "Loading backups..." : "No database backups created yet."}
            </div>
          ) : (
            backups.map((b) => (
              <div key={b.id} className="p-2.5 rounded-lg bg-nx-subtle border border-nx text-xs flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <div className="font-semibold text-nx-text truncate">{b.filename}</div>
                  <div className="text-[11px] text-nx-muted">
                    {Math.round((b.size_bytes || 0) / 1024)} KB • {b.status}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={async () => {
                    try {
                      const res = await apiFetch(`/api/backups/${b.id}/validate`, { method: "POST" });
                      pushToast(
                        res?.valid ? "Backup checksum verified" : "Backup checksum mismatch!",
                        res?.valid ? "success" : "error"
                      );
                    } catch (err) {
                      pushToast(err instanceof Error ? err.message : "Validation failed", "error");
                    }
                  }}
                  className="inline-flex items-center gap-1 px-2 py-1 rounded bg-nx-chip border border-nx text-[11px] text-nx-secondary hover:text-nx-text cursor-pointer"
                >
                  <CheckCircle2 size={11} /> Verify
                </button>
              </div>
            ))
          )}
        </div>
      </div>

      {/* Add Secret Modal (masked input) */}
      <GlassModal
        open={secretOpen}
        title="Add Encrypted Secret"
        description="Values are encrypted at rest with Fernet and never returned by the API."
        onClose={() => {
          setSecretOpen(false);
          setSecValue("");
        }}
        maxWidth="max-w-md"
        footer={
          <>
            <button
              type="button"
              onClick={() => {
                setSecretOpen(false);
                setSecValue("");
              }}
              className="px-3 py-1.5 rounded-xl bg-nx-chip border border-nx text-xs text-nx-secondary cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={!secName.trim() || !secValue || busy}
              onClick={async () => {
                setBusy(true);
                setError(null);
                try {
                  await apiFetch("/api/secrets", {
                    method: "POST",
                    body: JSON.stringify({ name: secName.trim(), secret_type: secType, value: secValue }),
                  });
                  setSecretOpen(false);
                  setSecValue("");
                  pushToast("Secret saved encrypted", "success");
                  await loadAll();
                } catch (err) {
                  setError(err instanceof Error ? err.message : "Failed to add secret");
                } finally {
                  setBusy(false);
                }
              }}
              className="glass-pill-active px-3.5 py-1.5 rounded-xl text-xs font-medium text-white disabled:opacity-50 cursor-pointer"
            >
              Save Secret
            </button>
          </>
        }
      >
        <div className="space-y-3">
          <div>
            <label htmlFor="sec-name" className="block text-xs font-medium text-nx-secondary mb-1">
              Secret Name
            </label>
            <input
              id="sec-name"
              type="text"
              value={secName}
              onChange={(e) => setSecName(e.target.value)}
              placeholder="e.g. zabbix_prod_token"
              className="glass-input w-full rounded-xl px-3 py-2 text-xs"
              autoFocus
            />
          </div>
          <div>
            <label htmlFor="sec-type" className="block text-xs font-medium text-nx-secondary mb-1">
              Type
            </label>
            <select
              id="sec-type"
              value={secType}
              onChange={(e) => setSecType(e.target.value)}
              className="glass-input w-full rounded-xl px-3 py-2 text-xs"
            >
              <option value="api_token">API Token</option>
              <option value="password">Password</option>
              <option value="ssh_key">SSH Key / Passphrase</option>
              <option value="webhook">Webhook Secret</option>
            </select>
          </div>
          <div>
            <label htmlFor="sec-val" className="block text-xs font-medium text-nx-secondary mb-1">
              Secret Value
            </label>
            <input
              id="sec-val"
              type="password"
              autoComplete="new-password"
              value={secValue}
              onChange={(e) => setSecValue(e.target.value)}
              placeholder="Enter secret value"
              className="glass-input w-full rounded-xl px-3 py-2 text-xs"
            />
          </div>
        </div>
      </GlassModal>

      {/* Rotate Secret Modal */}
      <GlassModal
        open={Boolean(rotateTarget)}
        title={`Rotate "${rotateTarget?.name || ""}"`}
        description="Replace the encrypted value with a new rotated credential."
        onClose={() => {
          setRotateTarget(null);
          setRotateValue("");
        }}
        maxWidth="max-w-md"
        footer={
          <>
            <button
              type="button"
              onClick={() => {
                setRotateTarget(null);
                setRotateValue("");
              }}
              className="px-3 py-1.5 rounded-xl bg-nx-chip border border-nx text-xs text-nx-secondary cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={!rotateValue || busy}
              onClick={async () => {
                if (!rotateTarget) return;
                setBusy(true);
                setError(null);
                try {
                  await apiFetch(`/api/secrets/${rotateTarget.id}/rotate`, {
                    method: "POST",
                    body: JSON.stringify({ new_value: rotateValue }),
                  });
                  setRotateTarget(null);
                  setRotateValue("");
                  pushToast("Secret rotated", "success");
                  await loadAll();
                } catch (err) {
                  setError(err instanceof Error ? err.message : "Failed to rotate secret");
                } finally {
                  setBusy(false);
                }
              }}
              className="glass-pill-active px-3.5 py-1.5 rounded-xl text-xs font-medium text-white disabled:opacity-50 cursor-pointer"
            >
              Rotate Secret
            </button>
          </>
        }
      >
        <label htmlFor="sec-rotate-val" className="block text-xs font-medium text-nx-secondary mb-1">
          New Secret Value
        </label>
        <input
          id="sec-rotate-val"
          type="password"
          autoComplete="new-password"
          value={rotateValue}
          onChange={(e) => setRotateValue(e.target.value)}
          placeholder="Enter new secret value"
          className="glass-input w-full rounded-xl px-3 py-2 text-xs"
          autoFocus
        />
      </GlassModal>
    </div>
  );
}
