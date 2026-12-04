---
name: id-photo-editor
description: Edit and validate an uploaded real ID or visa photograph without replacing the person. Use for passport, Hong Kong TTPS, and other official photo preparation. Require original-image binding, sequential review gates, uniform crop and actual file validation.
---
# Mandatory workflow (fail closed)
Keep the original immutable and private. Keep all images, hashes, landmarks, logs and reports outside source control. Never generate a person from text. Never substitute a previous generated portrait for the original. Read references/hong-kong-ttps.md when applicable; distinguish official requirements from user targets and verify whether editing is allowed.

Use scripts/gate.py for every stage, in order. Its private state file is not a report of truth: record evidence only after performing the actual step. The gate verifies file hashes and ordering, not facial identity or tool provenance. Do not fabricate confirmations. Stop if a required capability or evidence is missing.

1. Rules: verify official source and target parameters; record evidence.
2. Original analysis: open the exact user attachment, measure actual file properties and landmarks, document allowed edits and planned crop. Never call the model before steps 1 and 2 pass.
3. Edit: use reference-image editing with the exact original image attached and verifiable tool input. Do not use text-to-image or a generic description of the person. Restrict changes to requested background, clothing and light; preserve hair, eyes, nose, mouth, face outline, expression, proportions and texture. If the tool cannot explicitly bind the original or provide evidence, STOP; recommend a real retake. Record original and candidate hashes, edit mode and tool evidence. No traditional cutout, face warp or beautification.
4. Original fidelity review: compare candidate and original side by side at comparable scale. Reject any visible change in face shape, hair, individual features or expression; unknown is not pass. A human visual review is not biometric proof. Reject before crop, retry from original only (maximum 3 attempts). Never reuse rejected candidate.
5. Precise calibration: run gate crop with actual candidate landmarks. The underlying photo.py computes one uniform scale and refuses out-of-bounds crops. Do not stretch or synthesize missing pixels. Record output hash.
6. Numeric check: reopen exact output, measure final landmarks independently, run photo.inspect; do not infer actual landmarks from target parameters. A failed check stops delivery.
7. Visual check: inspect final output at full resolution for fidelity, edge quality, background, lighting, clothes, expression, clarity, visible marks and framing. Unknown is not pass. Recheck original comparison. Record evidence.
8. Delivery: only use gate delivery after all preceding gates pass and the source, candidate and export hashes still match. Provide standalone JPEG and separate actual-data report; disclose manual estimates, limitations and official acceptance uncertainty. If blocked, provide failure reason, not a compliant photo.

Use `python scripts/gate.py --help` for commands. Direct photo.py is a low-level utility, not an approval mechanism. On numeric/visual failure fix the affected stage and repeat dependent gates in a new private run; never waive failed requirements. The model must not publish intermediate candidates as approved outputs.
