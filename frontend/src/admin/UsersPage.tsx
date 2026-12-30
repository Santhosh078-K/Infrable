import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, KeyRound, Plus, RefreshCw, Shield, Users, XCircle } from "lucide-react";
import { formatApiErrorDetail, getToken } from "../services/api";
import { GlassModal, useToast } from "../components/glass";

export function UsersPage() {
  const { pushToast } = useToast();
  const [users, setUsers] = useState<any[]>([]);
  const [roles, setRoles] = useState<any[]>([]);
  const [approvals, setApprovals] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Create User Modal
  const [userModalOpen, setUserModalOpen] = useState(false);
  const [newUser, setNewUser] = useState({ username: "", email: "", password: "", role: "operator" });

  // Reset Password Modal
  const [resetTarget, setResetTarget] = useState<any | null>(null);
  const [resetPassword, setResetPassword] = useState("");

  // Add Role Modal
  const [roleModalOpen, setRoleModalOpen] = useState(false);
  const [roleName, setRoleName] = useState("");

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
      const [u, r, a] = await Promise.all([
        apiFetch("/api/users"),
        apiFetch("/api/roles"),
        apiFetch("/api/approvals"),
      ]);
      setUsers(u);
      setRoles(r);
      setApprovals(a);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load users and roles");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-3">
          <div className="p-2.5 rounded-xl bg-blue-500/15 border border-blue-500/30 text-blue-700 dark:text-blue-400">
            <Users size={20} />
          </div>
          <div>
            <h1 className="text-lg font-bold text-nx-text">Users, RBAC &amp; Approvals</h1>
            <p className="text-xs text-nx-muted">
              Manage user accounts, custom roles, and separation-of-duties approvals.
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={loadAll}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-nx-chip text-nx-secondary text-xs border border-nx cursor-pointer"
          >
            <RefreshCw size={13} className={loading ? "animate-spin" : ""} /> Refresh
          </button>
          <button
            type="button"
            onClick={() => {
              setNewUser({ username: "", email: "", password: "", role: "operator" });
              setUserModalOpen(true);
            }}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-white text-xs font-medium cursor-pointer"
          >
            <Plus size={13} /> Add User
          </button>
        </div>
      </div>

      {error && (
        <div role="alert" className="nx-badge-error p-3 rounded-xl border text-xs">
          {error}
        </div>
      )}

      <div className="p-4 rounded-xl bg-nx-surface border border-nx overflow-x-auto">
        <h3 className="text-xs font-semibold text-nx-text mb-3">User Accounts ({users.length})</h3>
        <table className="w-full text-left text-xs">
          <thead>
            <tr className="border-b border-nx text-nx-muted">
              <th className="pb-2">Username</th>
              <th className="pb-2">Email</th>
              <th className="pb-2">Role</th>
              <th className="pb-2">Status</th>
              <th className="pb-2 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-nx-divider">
            {users.length === 0 ? (
              <tr>
                <td colSpan={5} className="py-6 text-center text-nx-muted">
                  {loading ? "Loading users..." : "No users found."}
                </td>
              </tr>
            ) : (
              users.map((u) => (
                <tr key={u.id}>
                  <td className="py-2 font-medium text-nx-text">{u.username}</td>
                  <td className="py-2 text-nx-muted">{u.email}</td>
                  <td className="py-2 text-cyan-700 dark:text-cyan-400 capitalize">{u.role}</td>
                  <td className="py-2">
                    <span className={`px-2 py-0.5 rounded border text-[10px] ${u.is_active ? "nx-badge-success" : "nx-badge-error"}`}>
                      {u.is_active ? "Active" : "Disabled"}
                    </span>
                  </td>
                  <td className="py-2 text-right space-x-1.5">
                    <button
                      type="button"
                      onClick={() => {
                        setResetTarget(u);
                        setResetPassword("");
                      }}
                      className="inline-flex items-center gap-1 px-2 py-1 rounded bg-nx-chip border border-nx text-[11px] text-nx-secondary hover:text-nx-text cursor-pointer"
                    >
                      <KeyRound size={11} /> Reset PW
                    </button>
                    <button
                      type="button"
                      onClick={async () => {
                        setError(null);
                        try {
                          await apiFetch(`/api/users/${u.id}`, {
                            method: "PUT",
                            body: JSON.stringify({ is_active: !u.is_active }),
                          });
                          pushToast(`User ${u.is_active ? "disabled" : "activated"}`, "success");
                          await loadAll();
                        } catch (err) {
                          setError(err instanceof Error ? err.message : "Failed to update user");
                        }
                      }}
                      className="px-2 py-1 rounded bg-nx-chip border border-nx text-[11px] text-nx-secondary hover:text-nx-text cursor-pointer"
                    >
                      {u.is_active ? "Disable" : "Enable"}
                    </button>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="p-4 rounded-xl bg-nx-surface border border-nx space-y-2">
          <div className="flex justify-between items-center">
            <h3 className="text-xs font-semibold text-nx-text flex items-center gap-1.5">
              <Shield size={14} className="text-blue-700 dark:text-blue-400" /> Custom Roles ({roles.length})
            </h3>
            <button
              type="button"
              onClick={() => {
                setRoleName("");
                setRoleModalOpen(true);
              }}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-blue-600 hover:bg-blue-500 text-white text-[11px] cursor-pointer"
            >
              <Plus size={12} /> Add Role
            </button>
          </div>
          {roles.length === 0 ? (
            <div className="py-6 text-center text-xs text-nx-muted">
              {loading ? "Loading roles..." : "No custom roles defined yet."}
            </div>
          ) : (
            roles.map((r) => (
              <div key={r.id} className="p-2.5 rounded-lg bg-nx-subtle border border-nx text-xs">
                <div className="font-semibold text-nx-text">{r.name}</div>
                <div className="text-[11px] text-nx-muted">{r.permissions.join(", ")}</div>
              </div>
            ))
          )}
        </div>

        <div className="p-4 rounded-xl bg-nx-surface border border-nx space-y-2">
          <h3 className="text-xs font-semibold text-nx-text">Pending &amp; Recent Approvals ({approvals.length})</h3>
          {approvals.length === 0 ? (
            <div className="py-6 text-center text-xs text-nx-muted">
              {loading ? "Loading approvals..." : "No approval requests yet."}
            </div>
          ) : (
            approvals.map((a) => (
              <div key={a.id} className="p-2.5 rounded-lg bg-nx-subtle border border-nx flex items-center justify-between text-xs">
                <div>
                  <div className="font-semibold text-nx-text">{a.target_name}</div>
                  <div className="text-[11px] text-nx-muted">{a.request_type} • {a.status}</div>
                </div>
                {a.status === "pending" && (
                  <div className="flex gap-1.5">
                    <button
                      type="button"
                      aria-label={`Approve ${a.target_name}`}
                      onClick={async () => {
                        try {
                          setError(null);
                          await apiFetch(`/api/approvals/${a.id}/decide`, {
                            method: "POST",
                            body: JSON.stringify({ decision: "approved" }),
                          });
                          pushToast("Approval granted", "success");
                          await loadAll();
                        } catch (err) {
                          setError(err instanceof Error ? err.message : "Failed to approve request");
                        }
                      }}
                      className="nx-badge-success p-1.5 rounded border cursor-pointer"
                      title="Approve"
                    >
                      <CheckCircle2 size={14} />
                    </button>
                    <button
                      type="button"
                      aria-label={`Reject ${a.target_name}`}
                      onClick={async () => {
                        try {
                          setError(null);
                          await apiFetch(`/api/approvals/${a.id}/decide`, {
                            method: "POST",
                            body: JSON.stringify({ decision: "rejected" }),
                          });
                          pushToast("Approval rejected", "info");
                          await loadAll();
                        } catch (err) {
                          setError(err instanceof Error ? err.message : "Failed to reject request");
                        }
                      }}
                      className="nx-badge-error p-1.5 rounded border cursor-pointer"
                      title="Reject"
                    >
                      <XCircle size={14} />
                    </button>
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      </div>

      {/* Add User Modal */}
      <GlassModal
        open={userModalOpen}
        title="Create User Account"
        description="Provision a new NexusOps user with RBAC role assignment."
        onClose={() => setUserModalOpen(false)}
        maxWidth="max-w-md"
        footer={
          <>
            <button type="button" onClick={() => setUserModalOpen(false)} className="px-3 py-1.5 rounded-xl bg-nx-chip border border-nx text-xs text-nx-secondary cursor-pointer">
              Cancel
            </button>
            <button
              type="button"
              disabled={!newUser.username.trim() || !newUser.email.trim() || newUser.password.length < 8 || busy}
              onClick={async () => {
                setBusy(true);
                setError(null);
                try {
                  await apiFetch("/api/users", {
                    method: "POST",
                    body: JSON.stringify({
                      username: newUser.username.trim(),
                      email: newUser.email.trim(),
                      password: newUser.password,
                      role: newUser.role,
                    }),
                  });
                  setUserModalOpen(false);
                  pushToast("User created", "success");
                  await loadAll();
                } catch (err) {
                  setError(err instanceof Error ? err.message : "Failed to create user");
                } finally {
                  setBusy(false);
                }
              }}
              className="glass-pill-active px-3.5 py-1.5 rounded-xl text-xs font-medium text-white disabled:opacity-50 cursor-pointer"
            >
              Create User
            </button>
          </>
        }
      >
        <div className="space-y-3">
          <div>
            <label htmlFor="usr-name" className="block text-xs font-medium text-nx-secondary mb-1">Username</label>
            <input id="usr-name" type="text" value={newUser.username} onChange={(e) => setNewUser((s) => ({ ...s, username: e.target.value }))} className="glass-input w-full rounded-xl px-3 py-2 text-xs" autoFocus />
          </div>
          <div>
            <label htmlFor="usr-email" className="block text-xs font-medium text-nx-secondary mb-1">Email</label>
            <input id="usr-email" type="email" value={newUser.email} onChange={(e) => setNewUser((s) => ({ ...s, email: e.target.value }))} className="glass-input w-full rounded-xl px-3 py-2 text-xs" />
          </div>
          <div>
            <label htmlFor="usr-pw" className="block text-xs font-medium text-nx-secondary mb-1">Password (min 8 chars)</label>
            <input id="usr-pw" type="password" autoComplete="new-password" value={newUser.password} onChange={(e) => setNewUser((s) => ({ ...s, password: e.target.value }))} className="glass-input w-full rounded-xl px-3 py-2 text-xs" />
          </div>
          <div>
            <label htmlFor="usr-role" className="block text-xs font-medium text-nx-secondary mb-1">Role</label>
            <select id="usr-role" value={newUser.role} onChange={(e) => setNewUser((s) => ({ ...s, role: e.target.value }))} className="glass-input w-full rounded-xl px-3 py-2 text-xs">
              <option value="viewer">Viewer</option>
              <option value="operator">Operator</option>
              <option value="administrator">Administrator</option>
            </select>
          </div>
        </div>
      </GlassModal>

      {/* Reset Password Modal */}
      <GlassModal
        open={Boolean(resetTarget)}
        title={`Reset Password: ${resetTarget?.username || ""}`}
        description="All active JWT sessions for this user will be immediately revoked."
        onClose={() => {
          setResetTarget(null);
          setResetPassword("");
        }}
        maxWidth="max-w-md"
        footer={
          <>
            <button type="button" onClick={() => setResetTarget(null)} className="px-3 py-1.5 rounded-xl bg-nx-chip border border-nx text-xs text-nx-secondary cursor-pointer">
              Cancel
            </button>
            <button
              type="button"
              disabled={resetPassword.length < 8 || busy}
              onClick={async () => {
                if (!resetTarget) return;
                setBusy(true);
                setError(null);
                try {
                  await apiFetch(`/api/users/${resetTarget.id}/reset-password`, {
                    method: "POST",
                    body: JSON.stringify({ new_password: resetPassword }),
                  });
                  setResetTarget(null);
                  setResetPassword("");
                  pushToast("Password reset & sessions revoked", "success");
                } catch (err) {
                  setError(err instanceof Error ? err.message : "Password reset failed");
                } finally {
                  setBusy(false);
                }
              }}
              className="glass-pill-active px-3.5 py-1.5 rounded-xl text-xs font-medium text-white disabled:opacity-50 cursor-pointer"
            >
              Reset Password
            </button>
          </>
        }
      >
        <label htmlFor="usr-reset-pw" className="block text-xs font-medium text-nx-secondary mb-1">
          New Password (min 8 characters)
        </label>
        <input
          id="usr-reset-pw"
          type="password"
          autoComplete="new-password"
          value={resetPassword}
          onChange={(e) => setResetPassword(e.target.value)}
          className="glass-input w-full rounded-xl px-3 py-2 text-xs"
          autoFocus
        />
      </GlassModal>

      {/* Add Role Modal */}
      <GlassModal
        open={roleModalOpen}
        title="Add Custom Role"
        description="Creates a custom role definition with default read permissions."
        onClose={() => setRoleModalOpen(false)}
        maxWidth="max-w-md"
        footer={
          <>
            <button type="button" onClick={() => setRoleModalOpen(false)} className="px-3 py-1.5 rounded-xl bg-nx-chip border border-nx text-xs text-nx-secondary cursor-pointer">
              Cancel
            </button>
            <button
              type="button"
              disabled={!roleName.trim() || busy}
              onClick={async () => {
                setBusy(true);
                setError(null);
                try {
                  await apiFetch("/api/roles", {
                    method: "POST",
                    body: JSON.stringify({ name: roleName.trim(), permissions: ["inventory:read", "reports:read"] }),
                  });
                  setRoleModalOpen(false);
                  setRoleName("");
                  pushToast("Role created", "success");
                  await loadAll();
                } catch (err) {
                  setError(err instanceof Error ? err.message : "Failed to create role");
                } finally {
                  setBusy(false);
                }
              }}
              className="glass-pill-active px-3.5 py-1.5 rounded-xl text-xs font-medium text-white disabled:opacity-50 cursor-pointer"
            >
              Create Role
            </button>
          </>
        }
      >
        <label htmlFor="role-name" className="block text-xs font-medium text-nx-secondary mb-1">
          Role Name
        </label>
        <input
          id="role-name"
          type="text"
          value={roleName}
          onChange={(e) => setRoleName(e.target.value)}
          placeholder="e.g. auditor"
          className="glass-input w-full rounded-xl px-3 py-2 text-xs"
          autoFocus
        />
      </GlassModal>
    </div>
  );
}
