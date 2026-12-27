import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Plus, Trash2 } from "lucide-react";
import { createAgent, deleteAgent, fetchAgents, updateAgent } from "../services/api/endpoints";
import { formatTimestamp } from "../services/api/formatters";
import type { ShippingAgent } from "../types/api";

export function AgentsPage({ isAdmin }: { isAdmin: boolean }) {
  const [agents, setAgents] = useState<ShippingAgent[]>([]);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [company, setCompany] = useState("");
  const [shippingLine, setShippingLine] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setAgents(await fetchAgents());
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleCreate(event: FormEvent) {
    event.preventDefault();
    setError(null);
    try {
      await createAgent({
        name: name.trim(),
        email: email.trim(),
        company: company.trim() || undefined,
        shipping_line: shippingLine.trim() || undefined,
      });
      setName("");
      setEmail("");
      setCompany("");
      setShippingLine("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add agent");
    }
  }

  async function handleToggle(agent: ShippingAgent) {
    await updateAgent(agent.id, { is_active: !agent.is_active });
    await load();
  }

  async function handleDelete(agent: ShippingAgent) {
    await deleteAgent(agent.id);
    await load();
  }

  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-lg font-bold text-slate-900">Shipping Agents</h2>
        <p className="text-xs text-slate-500">
          Directory of clearing &amp; shipping agents with outbound cooldown tracking.
        </p>
      </div>

      {isAdmin ? (
        <form
          onSubmit={handleCreate}
          className="grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm sm:grid-cols-5"
        >
          {error ? <p className="text-xs text-red-600 sm:col-span-5">{error}</p> : null}
          <input
            required
            placeholder="Agent Name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
          <input
            required
            type="email"
            placeholder="Email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
          <input
            placeholder="Company"
            value={company}
            onChange={(e) => setCompany(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
          <input
            placeholder="Shipping Line"
            value={shippingLine}
            onChange={(e) => setShippingLine(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
          <button
            type="submit"
            className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-[#2563EB] px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700"
          >
            <Plus className="h-4 w-4" />
            Add Agent
          </button>
        </form>
      ) : null}

      <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-slate-100 bg-slate-50 text-xs font-semibold text-slate-500">
            <tr>
              <th className="px-4 py-3">Name</th>
              <th className="px-4 py-3">Email</th>
              <th className="px-4 py-3">Company</th>
              <th className="px-4 py-3">Shipping Line</th>
              <th className="px-4 py-3">Last Emailed</th>
              <th className="px-4 py-3">Status</th>
              {isAdmin ? <th className="px-4 py-3 text-right">Actions</th> : null}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {agents.length === 0 ? (
              <tr>
                <td colSpan={7} className="px-4 py-8 text-center text-slate-400">
                  No shipping agents registered yet.
                </td>
              </tr>
            ) : (
              agents.map((agent) => (
                <tr key={agent.id}>
                  <td className="px-4 py-3 font-semibold text-slate-800">{agent.name}</td>
                  <td className="px-4 py-3 text-slate-600">{agent.email}</td>
                  <td className="px-4 py-3 text-slate-600">{agent.company || "—"}</td>
                  <td className="px-4 py-3 text-slate-600">{agent.shipping_line || "—"}</td>
                  <td className="px-4 py-3 text-slate-500">
                    {formatTimestamp(agent.last_emailed_at)}
                  </td>
                  <td className="px-4 py-3">
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                        agent.is_active
                          ? "bg-emerald-50 text-emerald-700"
                          : "bg-slate-100 text-slate-500"
                      }`}
                    >
                      {agent.is_active ? "Active" : "Paused"}
                    </span>
                  </td>
                  {isAdmin ? (
                    <td className="px-4 py-3 text-right">
                      <div className="inline-flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => handleToggle(agent)}
                          className="rounded-md border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-600 hover:bg-slate-50"
                        >
                          {agent.is_active ? "Disable" : "Enable"}
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDelete(agent)}
                          aria-label={`Remove ${agent.name}`}
                          className="rounded-md p-1 text-slate-400 hover:bg-red-50 hover:text-red-600"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    </td>
                  ) : null}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
