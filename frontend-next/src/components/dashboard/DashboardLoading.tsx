import BrandLogo from "@/components/BrandLogo";
import LoadingMark from "../LoadingMark";

/** Branded first-paint and session-check loader for the dark creator studio. */
export default function DashboardLoading() {
  return (
    <main
      role="status"
      aria-label="Loading RelatiV dashboard"
      className="dashboard-loading fixed inset-0 z-[100] grid min-h-screen place-items-center overflow-hidden bg-[#0E0F12] text-[#F2EFE9]"
    >
      <div
        className="pointer-events-none absolute inset-0"
        aria-hidden="true"
        style={{
          background:
            "radial-gradient(ellipse 60% 45% at 50% 35%, rgba(77, 116, 255, 0.11) 0%, transparent 65%)",
        }}
      />
      <div className="relative flex flex-col items-center gap-5 px-6">
        <div className="relative grid place-items-center">
          <div
            aria-hidden="true"
            className="absolute -inset-3 rounded-[34px] border border-[#4D74FF]/30 motion-safe:animate-pulse"
          />
          <LoadingMark size={92} />
        </div>
        <BrandLogo onDark iconWidth={32} />
        <div className="flex flex-col items-center gap-2.5">
          <span className="text-xs font-medium tracking-[0.14em] text-zinc-300">
            Opening your studio
          </span>
        </div>
      </div>
    </main>
  );
}
