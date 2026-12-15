import Image from "next/image";

/** Branded first-paint and session-check loader for the creator studio. */
export default function DashboardLoading() {
  return (
    <main
      role="status"
      aria-label="Loading RelatiV dashboard"
      className="dashboard-loading fixed inset-0 z-[100] grid min-h-screen place-items-center overflow-hidden bg-[#F6F3EC] text-[#141519]"
    >
      <div className="dashboard-loading__glow" aria-hidden="true" />
      <div className="relative flex flex-col items-center gap-5">
        <Image src="/brand/relativ-mark.svg" width={116} height={116} alt="" unoptimized />
        <span className="font-display text-lg font-semibold tracking-tight text-[#141519]">RelatiV</span>
        <span className="text-xs tracking-[0.18em] text-[#666E7D]">OPENING YOUR STUDIO</span>
      </div>
    </main>
  );
}
