---
name: id-photo-editor
description: Edit an uploaded ID or visa photograph with minimal visual changes, deterministic aspect-preserving crop and JPEG export, and evidence-based validation. Use for passport, Hong Kong TTPS and other official photo preparation or checking.
---
# Workflow
1. Keep the original private and immutable. Never commit images, landmarks, reports, paths or personal metadata. Work outside the repository.
2. Verify current application-specific official requirements; read references/hong-kong-ttps.md for the TTPS starting profile. Separate official rules and user targets. If digital editing is prohibited or unclear, disclose that and favor a fresh photograph.
3. Inspect original dimensions and manually locate crown, chin and face center. Document proposed changes. Do not fabricate landmarks.
4. If visual editing is requested, use the image editing model only for background, lighting and clothing as permitted; preserve facial features, hair and expression. No hard masking, cutout, face warp or beautification. Do not generate text or a report inside the photo.
5. Compare candidate side by side with original; reject visible feature drift. Identity preservation cannot be proven by appearance alone. Re-measure landmarks on the candidate.
6. Run scripts/photo.py crop using measured coordinates, outside the repo. This uses a single uniform scale and refuses a crop outside the image. Do not stretch or synthesize missing shoulders.
7. Reopen the exported file; run scripts/photo.py inspect. Manually remeasure final landmarks and inspect background, edges, shadows, expression, clothes and fidelity at full resolution. Record actual values, distinguish measured vs estimated. Never assume target equals actual.
8. Only label a result compliant with the chosen profile when every required check is supported. Unknown is not pass. Official acceptance cannot be guaranteed. Retry failed stages at most three times; stop with a truthful report if unresolved. If image editing is unavailable, do not substitute a hard cutout.
9. Deliver standalone JPEG plus separate private report; never upload either to source control.
