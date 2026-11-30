import Link from "next/link";

const CARDS = [
  {
    href: "/customer",
    title: "손님 MTS (모의)",
    body: "시세 보기와 모의 주문. 장애 시간에 주문하면 장애 에러가 나고, 장애가 끝나면 보상 제안을 원탭으로 수락하거나 이의를 제기한다.",
  },
  {
    href: "/ops",
    title: "운영 콘솔",
    body: "장애 선언·종료, 보상 제안 현황, 감사 기록. 장애를 종료하면 보상 워커가 영향 손님 모두에게 제안을 만든다.",
  },
  {
    href: "/counselor",
    title: "상담원 도우미",
    body: "손님의 주문 기록과 보상 판정을 한 화면에서 보고, 손님 말(문장)을 청구서로 정리해 기록과 대조한다.",
  },
];

export default function Home() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">MTS 장애 손님 보호 시스템</h1>
        <p className="mt-1 text-muted">
          위쪽 화면마다 시뮬레이션 시각을 고르면, 합성 데이터의 그 시각 시세·장애 상태로 동작합니다.
        </p>
      </div>
      <div className="grid gap-4 md:grid-cols-3">
        {CARDS.map((c) => (
          <Link key={c.href} href={c.href} className="card hover:border-accent">
            <h2 className="font-semibold">{c.title}</h2>
            <p className="mt-2 text-sm text-muted">{c.body}</p>
          </Link>
        ))}
      </div>
    </div>
  );
}
