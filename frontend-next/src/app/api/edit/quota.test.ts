import { it, expect, vi } from "vitest";
import { claimEditRequest } from "./quota";

const tester = {email: "deeprajsharma592@gmail.com", email_confirmed_at: "yes"};
it("charges only authenticated users and fails closed on unavailable counters", async () => {
  const rpc = vi.fn().mockResolvedValueOnce({data:true}).mockResolvedValueOnce({data:false}).mockRejectedValueOnce(Error("private"));
  const client = {rpc} as unknown as Parameters<typeof claimEditRequest>[0];
  expect((await claimEditRequest(client,null))?.status).toBe(403);
  expect(rpc).not.toHaveBeenCalled();
  expect(await claimEditRequest(client,tester)).toBeNull();
  expect(rpc).toHaveBeenCalledWith("claim_riv_faceless_request");
  expect((await claimEditRequest(client,tester))?.status).toBe(429);
  expect((await claimEditRequest(client,tester))?.status).toBe(503);
});
