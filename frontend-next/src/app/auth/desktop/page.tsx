import type { Metadata } from "next";
import DesktopConsent from "./DesktopConsent";
import { parseRequest } from "./handoff";

export const metadata: Metadata = {
  title: "Connect RelatiV Desktop",
  robots: { index: false, follow: false },
  referrer: "origin",
};

export default async function DesktopPage({ searchParams }: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const request = parseRequest(await searchParams);
  return (
    <section className="mx-auto my-20 max-w-md rounded-lg bg-[#FAF8F3] p-8 text-[#141519] shadow-sm">
      <h1 className="mb-5 text-2xl font-semibold">
        {request?.mode === "sync" ? "Sync RelatiV Studio" : "Connect RelatiV Desktop"}
      </h1>
      {request ? (
        <DesktopConsent key={request.port + request.state + (request.mode ?? "")} {...request} />
      ) : (
        <p>This connection link is invalid. Start again in RelatiV Desktop.</p>
      )}
    </section>
  );
}
