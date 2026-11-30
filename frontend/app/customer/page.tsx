"use client";
// 손님 모의 MTS: 시세 → 주문 → (장애면) 에러 화면 → 보상 제안 원탭 수락 / 이의 제기
import { useCallback, useEffect, useState } from "react";
import { Line, LineChart, ResponsiveContainer, Tooltip, YAxis } from "recharts";
import { api, asCustomer, errMsg, won, type Decision, type Me, type Order, type Quote } from "@/lib/api";
import { SimBar, hhmm, useSim } from "@/lib/sim";

type Sym = { symbol: string; name: string };

export default function CustomerPage() {
  const { at, customerId } = useSim();
  const h = asCustomer(customerId);
  const [me, setMe] = useState<Me | null>(null);
  const [syms, setSyms] = useState<Sym[]>([]);
  const [sym, setSym] = useState("005930");
  const [quote, setQuote] = useState<Quote | null>(null);
  const [orders, setOrders] = useState<Order[]>([]);
  const [offers, setOffers] = useState<Decision[]>([]);
  const [result, setResult] = useState<Order | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.GET("/symbols").then(({ data }) => data && setSyms(data));
  }, []);

  const refresh = useCallback(async () => {
    const [m, o, d] = await Promise.all([
      api.GET("/me", { params: { header: h } }),
      api.GET("/me/orders", { params: { header: h } }),
      api.GET("/me/decisions", { params: { header: h } }),
    ]);
    setMe(m.data ?? null);
    setOrders(o.data ?? []);
    setOffers(d.data ?? []);
    setError(m.error ? `손님 ${customerId}: ${errMsg(m.error)}` : "");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [customerId]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  useEffect(() => {
    api
      .GET("/quotes/{symbol}", { params: { path: { symbol: sym }, query: { at } } })
      .then(({ data }) => setQuote(data ?? null));
  }, [sym, at]);

  return (
    <div className="space-y-4">
      <SimBar as="customer" />
      {error && <p className="text-danger text-sm">{error}</p>}
      <div className="grid gap-4 lg:grid-cols-[380px_1fr]">
        {/* 휴대폰 모양 화면 */}
        <section className="card mx-auto w-full max-w-[380px] space-y-4">
          <div className="flex items-baseline justify-between">
            <div>
              <div className="font-semibold">{me?.name ?? "-"} 님</div>
              <div className="text-xs text-muted">
                {me?.account_masked} · {me?.os} · {me?.telecom} · v{me?.app_version}
              </div>
            </div>
            <div className="text-xs text-muted">{hhmm(at)}</div>
          </div>

          <div className="flex flex-wrap gap-1">
            {syms.map((s) => (
              <button
                key={s.symbol}
                onClick={() => setSym(s.symbol)}
                className={`tag border ${s.symbol === sym ? "border-accent text-accent" : "border-border text-muted"}`}
              >
                {s.name}
              </button>
            ))}
          </div>

          <QuoteBox quote={quote} />
          <OrderForm
            quote={quote}
            onDone={(o) => {
              setResult(o);
              refresh();
            }}
          />
          {result && <OrderResult o={result} onClose={() => setResult(null)} />}
          <Offers offers={offers} orders={orders} syms={syms} onChange={refresh} />
          <TextClaim onDone={refresh} />
        </section>

        <section className="card overflow-x-auto">
          <h2 className="mb-2 font-semibold">내 주문 내역</h2>
          <table className="w-full text-sm">
            <thead>
              <tr>
                {["시각", "종목", "구분", "가격", "수량", "결과"].map((c) => (
                  <th key={c} className="th">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {orders.map((o) => (
                <tr key={o.attempt_id}>
                  <td className="td">{o.ts.slice(5, 16).replace("T", " ")}</td>
                  <td className="td">{syms.find((s) => s.symbol === o.symbol)?.name ?? o.symbol}</td>
                  <td className={`td ${o.side === "buy" ? "text-up" : "text-down"}`}>
                    {o.side === "buy" ? "매수" : "매도"}
                  </td>
                  <td className="td">{won(o.price)}</td>
                  <td className="td">{o.qty}</td>
                  <td className="td">
                    {o.status === "filled" ? (
                      <span className="tag bg-ok/15 text-ok">체결</span>
                    ) : (
                      <span className="tag bg-danger/15 text-danger" title={o.error_text ?? ""}>
                        실패 {o.error_code}
                      </span>
                    )}
                  </td>
                </tr>
              ))}
              {!orders.length && (
                <tr>
                  <td className="td text-muted" colSpan={6}>
                    주문 내역이 없습니다
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </section>
      </div>
    </div>
  );
}

function QuoteBox({ quote }: { quote: Quote | null }) {
  if (!quote) return <div className="h-32 text-sm text-muted">시세 없음 (장 시간 밖)</div>;
  const first = quote.series[0] ?? quote.close;
  const diff = quote.close - first;
  const color = diff >= 0 ? "var(--up)" : "var(--down)";
  return (
    <div>
      <div className="flex items-baseline gap-2">
        <span className="font-semibold">{quote.name}</span>
        <span className="text-xs text-muted">{quote.symbol}</span>
      </div>
      <div className="text-2xl font-semibold" style={{ color }}>
        {won(quote.close)}
        <span className="ml-2 text-sm">
          {diff >= 0 ? "▲" : "▼"} {Math.abs(diff).toLocaleString("ko-KR")}
        </span>
      </div>
      <div className="h-24">
        <ResponsiveContainer>
          <LineChart data={quote.series.map((v, i) => ({ i, v }))}>
            <YAxis domain={["auto", "auto"]} hide />
            <Tooltip formatter={(v) => won(Number(v))} labelFormatter={() => ""} />
            <Line type="monotone" dataKey="v" stroke={color} dot={false} strokeWidth={2} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

function OrderForm({ quote, onDone }: { quote: Quote | null; onDone: (o: Order) => void }) {
  const { at, customerId } = useSim();
  const [side, setSide] = useState<"buy" | "sell">("buy");
  const [type, setType] = useState<"market" | "limit">("market");
  const [qty, setQty] = useState(10);
  const [price, setPrice] = useState<number | "">("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const submit = async () => {
    if (!quote) return;
    setBusy(true);
    setErr("");
    const { data, error } = await api.POST("/me/orders", {
      params: { query: { at }, header: asCustomer(customerId) },
      body: {
        symbol: quote.symbol,
        side,
        order_type: type,
        qty,
        price: type === "limit" && price !== "" ? price : null,
      },
    });
    setBusy(false);
    if (error) setErr(errMsg(error));
    else if (data) onDone(data);
  };

  return (
    <div className="space-y-2 rounded-lg border border-border p-3">
      <div className="grid grid-cols-2 gap-1">
        {(["buy", "sell"] as const).map((s) => (
          <button
            key={s}
            onClick={() => setSide(s)}
            className={`rounded-md py-1.5 font-medium ${
              side === s ? (s === "buy" ? "bg-up text-white" : "bg-down text-white") : "bg-bg text-muted"
            }`}
          >
            {s === "buy" ? "매수" : "매도"}
          </button>
        ))}
      </div>
      <div className="flex gap-2 text-sm">
        <select className="input" value={type} onChange={(e) => setType(e.target.value as "market" | "limit")}>
          <option value="market">시장가</option>
          <option value="limit">지정가</option>
        </select>
        {type === "limit" && (
          <input
            className="input w-28"
            type="number"
            placeholder={String(quote?.close ?? "")}
            value={price}
            onChange={(e) => setPrice(e.target.value ? Number(e.target.value) : "")}
          />
        )}
        <input
          className="input w-20"
          type="number"
          min={1}
          value={qty}
          onChange={(e) => setQty(Math.max(1, Number(e.target.value)))}
        />
        <span className="self-center text-muted">주</span>
      </div>
      <button className="btn w-full" disabled={busy || !quote} onClick={submit}>
        {busy ? "주문 중…" : `${side === "buy" ? "매수" : "매도"} 주문 (모의)`}
      </button>
      {err && <p className="text-sm text-danger">{err}</p>}
    </div>
  );
}

function OrderResult({ o, onClose }: { o: Order; onClose: () => void }) {
  const failed = o.status === "failed";
  return (
    <div
      role="alert"
      className={`rounded-lg border p-3 text-sm ${failed ? "border-danger bg-danger/10" : "border-ok bg-ok/10"}`}
    >
      <div className="flex justify-between">
        <strong className={failed ? "text-danger" : "text-ok"}>{failed ? "주문 실패" : "주문 체결 (모의)"}</strong>
        <button className="text-muted" onClick={onClose} aria-label="닫기">
          ✕
        </button>
      </div>
      {failed ? (
        <>
          <p className="mt-1">{o.error_text}</p>
          <p className="mt-1 text-xs text-muted">
            [{o.error_code}] {hhmm(o.ts)}
            {o.incident_id && " · 장애가 끝나면 보상 대상이면 앱에서 먼저 안내드립니다."}
          </p>
        </>
      ) : (
        <p className="mt-1">
          {won(o.price)} × {o.qty}주
        </p>
      )}
    </div>
  );
}

// 규칙 엔진의 메모 코드 → 손님에게 보이는 문장
const NOTE: Record<string, string> = {
  buying_power_unchecked: "주문 가능 금액은 확인 전이라, 확인되면 금액이 바뀔 수 있습니다",
  holdings_unchecked: "보유 수량은 확인 전이라, 확인되면 금액이 바뀔 수 있습니다",
};

// 판정 근거 한 줄 (규칙 엔진 LineItem)
type Item = {
  attempt_id: string;
  symbol: string;
  side: string;
  qty: number;
  fill_price: number;
  ref_price: number;
  amount: number;
  reason: string;
};
const REASON: Record<string, string> = {
  accepted: "보상",
  not_first: "같은 종목 첫 시도만 인정",
  offset: "반대 주문과 상계",
  not_executable: "그 가격엔 체결 불가",
  over_balance: "주문 가능 금액 초과",
  over_holding: "보유 수량 초과",
};

function Offers({
  offers,
  orders,
  syms,
  onChange,
}: {
  offers: Decision[];
  orders: Order[];
  syms: Sym[];
  onChange: () => void;
}) {
  const { customerId } = useSim();
  const [reason, setReason] = useState("");
  const [err, setErr] = useState("");
  const tsOf = (id: string) => orders.find((o) => o.attempt_id === id)?.ts;
  const nameOf = (s: string) => syms.find((x) => x.symbol === s)?.name ?? s;
  const respond = async (id: number, action: "accept" | "dispute") => {
    const { error } = await api.POST("/me/decisions/{decision_id}", {
      params: { path: { decision_id: id }, header: asCustomer(customerId) },
      body: { action, reason },
    });
    setErr(error ? errMsg(error) : "");
    setReason("");
    onChange();
  };
  if (!offers.length) return null;
  return (
    <div className="space-y-2">
      <h3 className="font-semibold">보상 안내</h3>
      {offers.map((d) => (
        <div key={d.id} className="rounded-lg border border-accent p-3 text-sm">
          <div className="flex justify-between">
            <span>{d.incident_id}</span>
            <span className="tag bg-bg text-muted">{{ offered: "제안", accepted: "수락함", disputed: "이의 제기" }[d.status] ?? d.status}</span>
          </div>
          <div className="mt-1 flex items-baseline justify-between">
            <span className="text-lg font-semibold">{won(d.amount)}</span>
            <span className="text-xs text-muted">규칙 {d.rule_version}</span>
          </div>
          <table className="mt-2 w-full text-xs">
            <thead>
              <tr className="text-muted">
                <th className="text-left font-normal">시도 시각</th>
                <th className="text-left font-normal">종목</th>
                <th className="text-right font-normal">수량</th>
                <th className="text-right font-normal">기준가</th>
                <th className="text-right font-normal">금액</th>
              </tr>
            </thead>
            <tbody>
              {(d.items as Item[]).map((it) => (
                <tr key={it.attempt_id} title={`체결 가능가 ${won(it.fill_price)}`}>
                  <td>{hhmm(tsOf(it.attempt_id))}</td>
                  <td>
                    {nameOf(it.symbol)} <span className={it.side === "buy" ? "text-up" : "text-down"}>{it.side === "buy" ? "매수" : "매도"}</span>
                  </td>
                  <td className="text-right">{it.qty}</td>
                  <td className="text-right">{won(it.ref_price)}</td>
                  <td className="text-right">{it.reason === "accepted" ? won(it.amount) : REASON[it.reason] ?? it.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <ul className="mt-1 text-xs text-muted">
            {d.notes.map((n, i) => (
              <li key={i}>· {NOTE[n] ?? n}</li>
            ))}
            {d.capped && <li>· 1건당 보상 상한이 적용되었습니다</li>}
          </ul>
          {d.status === "offered" && (
            <div className="mt-2 space-y-1">
              <button className="btn w-full" onClick={() => respond(d.id, "accept")}>
                한 번에 수락
              </button>
              <div className="flex gap-1">
                <input
                  className="input flex-1"
                  placeholder="다르다고 느끼면 이유를 적어 주세요"
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                />
                <button className="btn-ghost" onClick={() => respond(d.id, "dispute")}>
                  이의 제기
                </button>
              </div>
            </div>
          )}
        </div>
      ))}
      {err && <p className="text-sm text-danger">{err}</p>}
    </div>
  );
}

// 앱 기록이 없는 손님: 문장으로 청구. 빠진 항목이 있으면 다시 물어 문장에 덧붙여 재전송한다.
const FIELD: Record<string, string> = {
  symbol: "어떤 종목이었나요? (예: 삼성전자)",
  side: "사려고 하셨나요, 팔려고 하셨나요?",
  qty: "몇 주였나요?",
  time_from: "몇 시쯤이었나요? (예: 9시 5분)",
};

type TextResp = {
  status: "need_more_info" | "submitted";
  missing?: string[];
  extraction: { fields: Record<string, unknown>; source: string };
  claim?: { claim_id: string; category: string | null; incident_id: string | null; diffs: string[]; decision: Decision | null };
};

function TextClaim({ onDone }: { onDone: () => void }) {
  const { at, customerId } = useSim();
  const [text, setText] = useState("");
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [res, setRes] = useState<TextResp | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const send = async () => {
    const full = [text, ...Object.values(answers).filter(Boolean)].join(" ");
    setBusy(true);
    setErr("");
    const { data, error } = await api.POST("/me/claims/text", {
      params: { header: asCustomer(customerId) },
      body: { text: full, date: at.slice(0, 10) },
    });
    setBusy(false);
    if (error) return setErr(errMsg(error));
    const r = data as unknown as TextResp;
    setRes(r);
    if (r.status === "submitted") {
      setAnswers({});
      onDone();
    }
  };

  return (
    <div className="space-y-2 rounded-lg border border-border p-3 text-sm">
      <h3 className="font-semibold">말로 청구하기</h3>
      <textarea
        className="input w-full"
        rows={2}
        placeholder="예: 9시 5분쯤 삼성전자 10주 사려다 오류가 났어요"
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      {res?.status === "need_more_info" &&
        res.missing?.map((k) => (
          <label key={k} className="block">
            <span className="text-xs text-warn">{FIELD[k] ?? k}</span>
            <input
              className="input w-full"
              value={answers[k] ?? ""}
              onChange={(e) => setAnswers({ ...answers, [k]: e.target.value })}
            />
          </label>
        ))}
      <button className="btn-ghost w-full" disabled={busy || text.trim().length < 5} onClick={send}>
        {busy ? "확인 중…" : res?.status === "need_more_info" ? "답하고 다시 보내기" : "청구 보내기"}
      </button>
      {err && <p className="text-danger">{err}</p>}
      {res?.status === "submitted" && res.claim && (
        <p className="text-xs">
          접수됨 {res.claim.claim_id} · {res.claim.category ?? "-"}
          {res.claim.decision ? ` · 제안 ${won(res.claim.decision.amount)} (위 보상 안내에서 수락)` : " · 기록과 대조 후 안내드립니다"}
          {res.claim.diffs.length > 0 && <span className="block text-muted">기록과 다른 점: {res.claim.diffs.join(", ")}</span>}
        </p>
      )}
    </div>
  );
}
