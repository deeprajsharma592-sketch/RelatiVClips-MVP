# YouTube recovery

When the director returns no picks, validate prefiltered transcript spans locally. Preserve story, source window, duration, rights and overlap checks. Never start another paid call to fill a slot. If nothing qualifies, report a safe failure.

A metadata probe cannot prove media access. A YouTube verification challenge ends the attempt without a worker retry. The API checks recent failed tasks for the same owner and video ID after idempotency lookup and before credit reservation. For 15 minutes after failure, a new submission returns HTTP 409. Uploads and other videos remain available. An expired hold permits another attempt without guaranteeing access. Follow the authorized browser sign-in procedure if the keeper reports rejection.

Keep current and legacy challenge messages recognized together during rolling releases. Unknown job errors are replaced with a generic message at the status endpoint. Test with the source guard, dispatch, clip recovery and clip selection v2 suites.
