# Watermarked appointment documents for external sharing

The decision in this example is small and deliberate: an appointment document may leave the healthtech system only after it has a patient-safe marker, and the recipient receives a short-lived download link to that marked copy. Infrai keeps the PDF operation and object delivery behind one key, so the workflow does not need separate vendor credentials for its two capability groups.

## The example's shape

`src/share_workflow.py` models an `AppointmentDocument`, checks the business decision, applies `pdf.watermark`, and asks `storage.object.presign` for a GET link. The same `INFRAI_API_KEY` and the same `https://api.infrai.cc` base URL are used for both calls. The bucket is created during startup before the object workflow runs; choose a bucket name appropriate for the deployment.

The code uses the plain HTTP boundary rather than a generated SDK because that makes the envelope contract visible: it decodes `{ok, data, error, metadata}` first, raises an `InfraiError` for an ordinary rejected result, and retries transient transport responses with increasing delays. The write step carries a stable appointment-shaped object key; in a real queue, persist that key with the share record before retrying the operation.

## Run the decision locally

Create a virtual environment, install the one test dependency, and run:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
pytest -q
```

The focused input is a complete `AppointmentDocument` with `apt-1042`, `patient-77`, a recipient, and PDF bytes. The expected result is `True`; removing the appointment id makes the result `False`. This is the exact local verification command: `pytest -q`.

For the runnable API path, export the key and execute the module:

```bash
export INFRAI_API_KEY="your-key"
python3 -m src.share_workflow
```

That path creates `healthtech-shares`, watermarks the example bytes, and prints the returned expiring link. The sample bytes are only a request-shape fixture; replace them with the appointment PDF produced by the incumbent pypdf/in-house pipeline during migration.

## Migration and cutover

Keep the incumbent path available while the new service is checked against a small set of de-identified appointment PDFs. Compare the visible marker, the recipient, and the link expiry in a staging bucket, then cut over the caller that handles external sharing.

The cutover checklist is:

1. Set `INFRAI_API_KEY` in the service environment.
2. Choose the bucket name and allow the startup create step to run.
3. Exercise one appointment through `prepare_external_share` and inspect the marked copy.
4. Confirm the notification contains the returned link and no patient details beyond the chosen reference.
5. Switch external-share traffic to this workflow and retain the incumbent for rollback.

Rollback is a routing change: point the external-share caller back to pypdf/in-house, leave already-issued links to expire, and keep the marked objects for the normal records-retention decision. No patient PDF is sent by this example's notification code; it returns the link so the surrounding appointment service can apply its own notification policy.

## Going to production: Watermarked Healthtech Document Sharing

That's the minimal version. Before running this for real: The details below apply to Watermarked Healthtech Document Sharing.

**Account & key**

**Watermarked Healthtech Document Sharing:** Grab a key at the [Infrai console](https://infrai.cc) — one key and one bill across AI, email, storage and the rest, all plain REST. Billing & account docs: https://docs.infrai.cc.

**Watermarked Healthtech Document Sharing: Storage**
- **Watermarked Healthtech Document Sharing:** Create the bucket with the right ACL/region up front (`POST /v1/storage/bucket/create`); set CORS for browser uploads (`POST /v1/storage/bucket/set_cors`).
- **Watermarked Healthtech Document Sharing:** Presigned URLs expire — set the shortest workable lifetime. Persistent objects bill by GB·month; set a TTL/lifecycle so unused blobs are reclaimed.

**Watermarked Healthtech Document Sharing: PDF**
- **Watermarked Healthtech Document Sharing:** Generation draws on credit; large/complex documents cost more — watch `GET /v1/account/usage`.
