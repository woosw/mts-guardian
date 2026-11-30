"use client";
// 상담원 도우미: 손님 기록 한눈에 + 손님 말을 청구서로 정리해 기록과 대조.
// 보상 수량·가격은 언제나 기록 기준이고, 추출 결과는 손님에게 확인받는 용도다.
// 아래 "규정 묻기"는 RAG(설계 8): 보상기준·약관·매뉴얼·과거 장애 보고서의 조항을 인용해 답한다.
import { useCallback, useEffect, useState } from "react";
import { api, asCustomer, errMsg, won, type Decision, type Me, type Order } from "@/lib/api";
import type { components } from "@/lib/api-types";

type AskOut = components["schemas"]["AskOut"];
import { SimBar, useSim } from "@/lib/sim";

type TextResult = {
  status: "submitted" | "need_more_info";
  missing?: string[];
  extraction: {
    fields: Record<string, unknown>;
    source: string;
    prompt_version: string;
    needs_review: boolean;
    problems: string[];
    injection_score: number;
  };
  claim?: { claim_id: string; category: string | null; incident_id: string | null; diffs: string[]; decision: Decision | null };
};

const CATEGORY: Record<string, string> = {
  incident_failure: "장애로 실패한 주문 맞음",
  no_record: "주문 기록 없음",
  outside_incident: "장애 시간 밖",
  filled: "실제로는 체결됨",
  customer_error: "손님 원인 실패 (잔고·가격 제한)",
};

export default function CounselorPage() {
  const { at, customerId } = useSim();
  const h = asCustomer(customerId);
  const [me, setMe] = useState<Me | null>(null);
  const [orders, setOrders] = useState<Order[]>([]);
  const [decs, setDecs] = useState<Decision[]>([]);
  const [text, setText] = useState("");
  const [res, setRes] = useState<TextResult | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    const [m, o, d] = await Promise.all([
      api.GET("/me", { params: { header: h } }),
      api.GET("/me/orders", { params: { header: h } }),
      api.GET("/me/decisions", { params: { header: h } }),
    ]);
    setMe(m.data ?? null);
    setOrders(o.data ?? []);
    setDecs(d.data ?? []);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [customerId]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const submit = async () => {
    setBusy(true);
    setErr("");
    const { data, error } = await api.POST("/me/claims/text", {
      params: { header: h },
      body: { text, date: at.slice(0, 10) },
    });
    setBusy(false);
    if (error) setErr(errMsg(error));
    else setRes(data as unknown as TextResult);
    refresh();
  };

  const failed = orders.filter((o) => o.status === "failed");

  return (
    <div className="space-y-4">
      <SimBar as="counselor" />
      <div className="grid gap-4 lg:grid-cols-[1fr_1fr]">
        <section className="card space-y-3 text-sm">
          <h2 className="font-semibold">손님 기록</h2>
          {me ? (
            <div className="grid grid-cols-2 gap-1">
              <span className="text-muted">이름</span>
              <span>{me.name}</span>
              <span className="text-muted">계좌</span>
              <span>{me.account_masked}</span>
              <span className="text-muted">기기·통신사</span>
              <span>
                {me.os} · {me.telecom} · v{me.app_version}
              </span>
              <span className="text-muted">주문 / 실패</span>
              <span>
                {orders.length}건 / {failed.length}건
              </span>
            </div>
          ) : (
            <p className="text-muted">손님을 찾을 수 없습니다</p>
          )}
          <div>
            <h3 className="mb-1 font-medium">실패한 주문</h3>
            <ul className="space-y-1">
              {failed.map((o) => (
                <li key={o.attempt_id} className="rounded border border-border px-2 py-1">
                  {o.ts.slice(11, 16)} {o.symbol} {o.side === "buy" ? "매수" : "매도"} {o.qty}주 @ {won(o.price)}{" "}
                  <span className="text-danger">{o.error_code}</span>
                  {o.incident_id && <span className="text-muted"> · {o.incident_id}</span>}
                </li>
              ))}
              {!failed.length && <li className="text-muted">없음</li>}
            </ul>
          </div>
          <div>
            <h3 className="mb-1 font-medium">보상 판정</h3>
            <ul className="space-y-1">
              {decs.map((d) => (
                <li key={d.id} className="rounded border border-border px-2 py-1">
                  {d.incident_id} · <b>{won(d.amount)}</b> · {d.status} · 규칙 {d.rule_version}
                  {d.capped && " · 상한 적용"}
                </li>
              ))}
              {!decs.length && <li className="text-muted">없음</li>}
            </ul>
          </div>
        </section>

        <section className="card space-y-3 text-sm">
          <h2 className="font-semibold">손님 말 → 청구서</h2>
          <textarea
            className="input h-28 w-full"
            placeholder="예: 9시 5분쯤 삼성전자 10주 사려고 했는데 주문이 안 됐어요"
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          <button className="btn" disabled={busy || text.length < 5} onClick={submit}>
            {busy ? "정리 중…" : "정리하고 기록과 대조"}
          </button>
          {err && <p className="text-danger">{err}</p>}
          {res && <TextResultView r={res} />}
        </section>
      </div>
      <AskBox />
    </div>
  );
}

const EXAMPLES = [
  "손님이 전화 주문을 시도하지 않았는데 보상 대상인가요?",
  "매도 실패했는데 복구 후 가격이 올랐으면 보상이 얼마인가요?",
  "3월 12일 장애 원인이 뭐였나요?",
];

function AskBox() {
  const [q, setQ] = useState("");
  const [res, setRes] = useState<AskOut | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const ask = async (question: string) => {
    setQ(question);
    setBusy(true);
    setErr("");
    const { data, error } = await api.POST("/counselor/ask", { body: { question } });
    setBusy(false);
    if (error) setErr(errMsg(error));
    else setRes(data ?? null);
  };
  return (
    <section className="card space-y-3 text-sm">
      <h2 className="font-semibold">규정 묻기 (근거 조항 인용)</h2>
      <div className="flex gap-2">
        <input
          className="input flex-1"
          placeholder="예: 보상 상한이 얼마인가요?"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && q.length >= 2 && ask(q)}
        />
        <button className="btn" disabled={busy || q.length < 2} onClick={() => ask(q)}>
          {busy ? "찾는 중…" : "묻기"}
        </button>
      </div>
      <div className="flex flex-wrap gap-1">
        {EXAMPLES.map((x) => (
          <button key={x} className="tag border border-border text-muted" onClick={() => ask(x)}>
            {x}
          </button>
        ))}
      </div>
      {err && <p className="text-danger">{err}</p>}
      {res && (
        <div className={`rounded-lg border p-3 ${res.status === "answered" ? "border-accent" : "border-warn"}`}>
          <div className="mb-1 flex flex-wrap gap-1 text-xs">
            <span className="tag bg-bg text-muted">
              {{ answered: "답변", not_found: "근거 없음", refused: "답변 거절" }[res.status]}
            </span>
            <span className="tag bg-bg text-muted">
              {{ llm: "LLM 답변", extractive: "원문 발췌", guardrail: "가드레일" }[res.source] ?? res.source}
            </span>
            <span className="tag bg-bg text-muted">신뢰도 {res.confidence.toFixed(2)}</span>
          </div>
          <p>{res.answer}</p>
          {res.citations.length > 0 && (
            <ul className="mt-2 space-y-1 text-xs">
              {res.citations.map((c) => (
                <li key={c.id} className="rounded bg-bg px-2 py-1">
                  <b>{c.id.split("#")[0]}</b> {c.heading}: <span className="text-muted">“{c.quote}”</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}

function TextResultView({ r }: { r: TextResult }) {
  const ex = r.extraction;
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-1 text-xs">
        <span className="tag bg-bg text-muted">추출: {ex.source}</span>
        <span className="tag bg-bg text-muted">프롬프트 {ex.prompt_version}</span>
        {ex.needs_review && <span className="tag bg-warn/15 text-warn">사람 확인 필요</span>}
        {ex.injection_score > 0.5 && <span className="tag bg-danger/15 text-danger">지시 주입 의심</span>}
      </div>
      <table className="w-full text-xs">
        <tbody>
          {Object.entries(ex.fields).map(([k, v]) => (
            <tr key={k}>
              <td className="td text-muted">{k}</td>
              <td className="td">{v == null ? "—" : String(v)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {ex.problems.length > 0 && <p className="text-xs text-warn">문제: {ex.problems.join(", ")}</p>}
      {r.status === "need_more_info" ? (
        <p className="text-warn">손님에게 더 물어볼 것: {r.missing?.join(", ")}</p>
      ) : (
        r.claim && (
          <div className="rounded-lg border border-accent p-2">
            <div>
              대조 결과: <b>{CATEGORY[r.claim.category ?? ""] ?? r.claim.category}</b>
              {r.claim.incident_id && ` · ${r.claim.incident_id}`}
            </div>
            {r.claim.diffs.length > 0 && (
              <div className="text-xs text-warn">손님 말과 기록이 다른 항목: {r.claim.diffs.join(", ")} (보상은 기록 기준)</div>
            )}
            {r.claim.decision && (
              <div className="mt-1">
                보상 판정: <b>{won(r.claim.decision.amount)}</b> ({r.claim.decision.status})
              </div>
            )}
          </div>
        )
      )}
    </div>
  );
}
