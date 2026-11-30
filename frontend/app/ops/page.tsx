"use client";
// 운영 콘솔: 장애 선언 → 종료(구간 확정) → 보상 워커가 제안 → 현황·감사 기록
import { useCallback, useEffect, useState } from "react";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, errMsg, won, type Decision, type Incident } from "@/lib/api";
import { SimBar, hhmm, useSim } from "@/lib/sim";

type Audit = { at: string; actor: string; action: string; target: string; detail: Record<string, unknown> };

const FEATURE = { login: "로그인", order: "주문", quote: "시세" } as const;

export default function OpsPage() {
  const { at, role } = useSim();
  const asOps = { "x-role": role };
  const [incs, setIncs] = useState<Incident[]>([]);
  const [sel, setSel] = useState<string | null>(null);
  const [decs, setDecs] = useState<Decision[]>([]);
  const [audit, setAudit] = useState<Audit[]>([]);
  const [msg, setMsg] = useState("");

  const refresh = useCallback(async () => {
    const [i, a] = await Promise.all([
      api.GET("/incidents"),
      api.GET("/ops/audit", { params: { query: { limit: 30 }, header: asOps } }),
    ]);
    setIncs(i.data ?? []);
    setAudit((a.data as Audit[] | undefined) ?? []);
    if (a.error) setMsg(`운영 API 거부: ${errMsg(a.error)} (역할을 ops로 고르세요)`);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [role]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  useEffect(() => {
    api
      .GET("/ops/decisions", { params: { query: sel ? { incident_id: sel } : {}, header: asOps } })
      .then(({ data }) => setDecs(data ?? []));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sel, audit, role]);

  const active = (i: Incident) => i.start <= at && (i.end == null || at < i.end);

  const close = async (id: string) => {
    const { error } = await api.POST("/ops/incidents/{incident_id}/close", {
      params: { path: { incident_id: id }, header: asOps },
      body: { end: at },
    });
    setMsg(error ? errMsg(error) : `${id} 종료 (${hhmm(at)}). 보상 워커가 제안을 만듭니다.`);
    // 워커가 비동기로 처리하므로 잠시 뒤 다시 읽는다
    setTimeout(refresh, 1500);
    refresh();
  };

  const byIncident = Object.values(
    decs.reduce<Record<string, { incident: string; 제안: number; 수락: number; 이의: number }>>((acc, d) => {
      const r = (acc[d.incident_id] ??= { incident: d.incident_id.slice(-2), 제안: 0, 수락: 0, 이의: 0 });
      if (d.status === "accepted") r.수락++;
      else if (d.status === "disputed") r.이의++;
      else r.제안++;
      return acc;
    }, {}),
  );
  const total = decs.reduce((s, d) => s + d.amount, 0);

  return (
    <div className="space-y-4">
      <SimBar />
      {msg && <p className="text-sm text-accent">{msg}</p>}
      <div className="grid gap-4 lg:grid-cols-[1fr_340px]">
        <section className="card overflow-x-auto">
          <h2 className="mb-2 font-semibold">장애</h2>
          <table className="w-full text-sm">
            <thead>
              <tr>
                {["ID", "기능", "범위", "시작", "종료", "상태", ""].map((c) => (
                  <th key={c} className="th">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {incs.map((i) => (
                <tr
                  key={i.incident_id}
                  onClick={() => setSel(sel === i.incident_id ? null : i.incident_id)}
                  className={`cursor-pointer ${sel === i.incident_id ? "bg-accent/10" : ""}`}
                >
                  <td className="td font-mono text-xs">{i.incident_id}</td>
                  <td className="td">{FEATURE[i.feature as keyof typeof FEATURE] ?? i.feature}</td>
                  <td className="td text-xs">
                    {i.scope_os} / {i.scope_telecom}
                  </td>
                  <td className="td">{hhmm(i.start)}</td>
                  <td className="td">{hhmm(i.end)}</td>
                  <td className="td">
                    {active(i) ? (
                      <span className="tag bg-danger/15 text-danger">진행 중</span>
                    ) : i.status === "open" ? (
                      <span className="tag bg-warn/15 text-warn">미종료</span>
                    ) : (
                      <span className="tag bg-bg text-muted">종료</span>
                    )}
                  </td>
                  <td className="td">
                    {i.status === "open" && (
                      <button
                        className="btn-ghost text-xs"
                        disabled={at < i.start}
                        onClick={(e) => (e.stopPropagation(), close(i.incident_id))}
                      >
                        지금 시각으로 종료
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
        <Declare onDone={(m) => (setMsg(m), refresh())} />
      </div>

      <div className="grid gap-4 lg:grid-cols-[1fr_1fr]">
        <section className="card">
          <div className="mb-2 flex items-baseline justify-between">
            <h2 className="font-semibold">보상 제안 {sel && <span className="text-muted">· {sel}</span>}</h2>
            <span className="text-sm text-muted">
              {decs.length}건 · 합계 {won(total)}
            </span>
          </div>
          <div className="h-40">
            <ResponsiveContainer>
              <BarChart data={byIncident}>
                <XAxis dataKey="incident" tickLine={false} />
                <YAxis allowDecimals={false} width={30} />
                <Tooltip />
                <Bar dataKey="제안" stackId="a" fill="var(--accent)" />
                <Bar dataKey="수락" stackId="a" fill="var(--ok)" />
                <Bar dataKey="이의" stackId="a" fill="var(--warn)" />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div className="mt-2 max-h-64 overflow-y-auto">
            <table className="w-full text-sm">
              <tbody>
                {decs.slice(0, 100).map((d) => (
                  <tr key={d.id}>
                    <td className="td">{d.customer_id}</td>
                    <td className="td text-xs">{d.incident_id}</td>
                    <td className="td text-right">{won(d.amount)}</td>
                    <td className="td text-xs">
                      {d.capped && <span className="tag bg-warn/15 text-warn">상한</span>} {d.status}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
        <section className="card">
          <h2 className="mb-2 font-semibold">감사 기록</h2>
          <ul className="max-h-96 space-y-1 overflow-y-auto text-xs">
            {audit.map((a, i) => (
              <li key={i} className="border-t border-border pt-1">
                <span className="text-muted">{a.at.slice(11, 19)}</span> <b>{a.action}</b> {a.target}{" "}
                <span className="text-muted">({a.actor})</span>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}

function Declare({ onDone }: { onDone: (msg: string) => void }) {
  const { at, role } = useSim();
  const asOps = { "x-role": role };
  const [feature, setFeature] = useState<"order" | "login" | "quote">("order");
  const [os, setOs] = useState("all");
  const [tel, setTel] = useState("all");
  const [note, setNote] = useState("");
  const submit = async () => {
    const id = `INC-LIVE-${at.slice(11, 16).replace(":", "")}`;
    const { error } = await api.POST("/ops/incidents", {
      params: { header: asOps },
      body: { incident_id: id, start: at, feature, scope_os: os, scope_telecom: tel, note },
    });
    onDone(error ? errMsg(error) : `${id} 선언 (${hhmm(at)}부터)`);
  };
  return (
    <section className="card space-y-2 text-sm">
      <h2 className="font-semibold">장애 선언</h2>
      <p className="text-xs text-muted">시작 시각 = 시뮬레이션 시각 {hhmm(at)}</p>
      <div className="grid grid-cols-3 gap-1">
        <select className="input" value={feature} onChange={(e) => setFeature(e.target.value as typeof feature)}>
          <option value="order">주문</option>
          <option value="login">로그인</option>
          <option value="quote">시세</option>
        </select>
        <select className="input" value={os} onChange={(e) => setOs(e.target.value)}>
          {["all", "android", "ios"].map((v) => (
            <option key={v}>{v}</option>
          ))}
        </select>
        <select className="input" value={tel} onChange={(e) => setTel(e.target.value)}>
          {["all", "SKT", "KT", "LGU+"].map((v) => (
            <option key={v}>{v}</option>
          ))}
        </select>
      </div>
      <input className="input w-full" placeholder="메모 (예: 주문 서버 배포 후 오류)" value={note} onChange={(e) => setNote(e.target.value)} />
      <button className="btn w-full" onClick={submit}>
        선언
      </button>
    </section>
  );
}
