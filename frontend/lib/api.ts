// API 클라이언트: docs/api/openapi.json 에서 만든 타입(api-types.ts)을 쓴다.
// 명세가 바뀌면 `bash scripts/export_openapi.sh` → 타입이 바뀌고, 안 맞는 화면 코드는 타입 오류가 난다.
import createClient from "openapi-fetch";
import type { components, paths } from "./api-types";

export const api = createClient<paths>({ baseUrl: "/api" });

export type Schemas = components["schemas"];
export type Order = Schemas["OrderOut"];
export type Decision = Schemas["DecisionOut"];
export type Incident = Schemas["IncidentOut"];
export type Quote = Schemas["QuoteOut"];
export type Me = Schemas["MeOut"];

// 임시 인증 헤더 (백엔드 ADR 0011: OIDC 로 교체 예정)
// 명세에 헤더 파라미터로 적혀 있어서 params.header 로 넘긴다 (빠뜨리면 타입 오류).
export const asCustomer = (id: string) => ({ "x-customer-id": id });
export const asOps = { "x-role": "ops" };

export function errMsg(e: unknown): string {
  if (!e) return "";
  if (typeof e === "object" && e && "detail" in e) {
    const d = (e as { detail: unknown }).detail;
    return typeof d === "string" ? d : JSON.stringify(d);
  }
  return String(e);
}

export const won = (n: number | null | undefined) =>
  n == null ? "-" : n.toLocaleString("ko-KR") + "원";
