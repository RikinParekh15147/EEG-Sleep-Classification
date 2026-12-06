# Sleep Studio: previous version and pretrained ensemble upgrade

Date: 6 December 2026. Comparison baseline: commit `f17ceab` (`Add validated pretrained sleep-staging ensemble research pipeline`). The application integration and interactive pipeline diagrams were committed as checkpoint `29ce12b`. Local build, automated browser, Python, Node, and native desktop checks passed as recorded below. A fresh connected-runtime ensemble execution remains unverified because no active Colab session was available. Recorded research replay evidence is identified separately.

## Purpose

The previous commit completed and validated a research ensemble, but Sleep Studio still opened the retained Fast SCFormer-U model and its N1/N2 spectral refinement results. The application therefore did not expose the strongest completed research model as its main workflow. This upgrade makes the fitted pretrained ensemble the overall default, retains the previous implementation and its evidence for review, adds direct comparisons on matched inputs, and refreshes the interface.

No model is retrained as part of this application upgrade. Previously trained heads, fitted estimators, selected weights, temperature calibration, and pinned pretrained weights are reused.

## Before and after

| Area | Previous application | Upgrade |
| --- | --- | --- |
| Default model | Fast SCFormer-U with optional N1/N2 refinement | Fitted pretrained ensemble, with the previous model retained as an explicit option |
| Opening evidence | Archived `HMC-N1N2-20261007` NPZ evaluation | Reserved-cohort ensemble evaluation, with historical EDF and archived NPZ evidence accessible |
| Model outputs | Raw five-stage labels plus refined N1/N2 labels | Ensemble labels and calibrated five-stage probabilities; prior raw/refined labels retained in matched saved comparisons |
| Comparison | Raw model versus N1/N2 refinement | Previous raw/refined versus new ensemble on identical EDF epochs, separately from the old NPZ cohort |
| Input assumptions | Four-channel, 100 Hz, preprocessed NPZ examples and supported imports | Ensemble uses the research HMC EDF/scoring workflow; legacy NPZ inputs remain associated with the previous pipeline |
| Uncertainty | Original evidential uncertainty; refinement does not recalibrate it | Ensemble uncertainty is `1 - maximum calibrated probability`; old uncertainty retains its original meaning |
| Profiles | Training-reference architecture and spectral deviation profiles for the retained pipeline | Ensemble-derived sleep measurements require model-compatible reference evidence before deviation profiles can be enabled |
| Presentation | Existing refinement-focused workspace | Refreshed model-aware overview, comparison, results, and model information |

The completed file changes and validation outcomes are recorded below.

## Results and valid comparisons

### Same-input comparison: reserved complete EDF cohort

These methods were evaluated on the **same 20 reserved recordings and 17,937 complete 30-second annotated EDF epochs**. This is the valid model comparison for the new ensemble.

| Method | Accuracy | Macro F1 |
| --- | ---: | ---: |
| Previous retained SCFormer-U, raw labels | 66.96% | 64.28% |
| Previous retained SCFormer-U with N1/N2 refinement | 67.86% | 64.69% |
| Strongest individual trained head, SleepTransformer | 78.89% | 76.25% |
| New validation-selected pretrained ensemble | **82.04%** | **77.88%** |

Relative to the matched refined baseline, the ensemble improves accuracy by **14.18 percentage points** and macro F1 by **13.19 percentage points**. The paired recording-bootstrap 95% interval for the accuracy gain is **+10.33 to +18.77 points**. These are recorded research results, not newly measured application performance.

The stage-level gains are uneven. The following F1 values use the same reserved EDF epochs:

| Stage | Previous refined F1 | New ensemble F1 | Difference, percentage points |
| --- | ---: | ---: | ---: |
| Wake | 83.66% | 91.57% | +7.91 |
| N1 | 38.99% | 47.04% | +8.05 |
| N2 | 66.87% | 81.69% | +14.82 |
| N3 | 77.27% | 81.44% | +4.17 |
| REM | 56.65% | 87.67% | +31.02 |

Higher F1 does not mean every stage's recall improved. N1 recall decreases from 49.14% to 37.76%, while its precision increases from 32.32% to 62.38%; N3 recall decreases from 86.02% to 76.78%. These tradeoffs remain visible in confusion matrices and per-stage reports.

The recorded research comparison also measures errors in sleep summaries against the same scored intervals. Values below are mean absolute errors over 20 recordings, not signed changes in an individual's sleep:

| Measurement error | Previous refined baseline | New ensemble |
| --- | ---: | ---: |
| Total sleep time, minutes | 14.28 | 11.38 |
| Evaluated-window sleep efficiency, percentage points | 3.01 | 2.49 |
| Sleep onset latency, minutes | 14.48 | 4.30 |
| WASO, minutes | 21.60 | 8.38 |
| REM latency, minutes | 45.35 | 11.90 |
| Project fragmentation index, transitions per TST hour | 22.42 | 6.63 |

### Archived NPZ evidence remains separate

The old saved application run, `HMC-N1N2-20261007`, contains **3,109 stored NPZ epochs across four recordings**:

| Archived method | Accuracy | Macro F1 |
| --- | ---: | ---: |
| Retained SCFormer-U, raw labels | 55.45% | 57.42% |
| N1/N2 refinement | 59.34% | 59.51% |

Do not subtract 59.34% from 82.04% and describe the result as a matched model improvement. The input epoch protocol, recording cohort, and denominator changed. In particular, the archived SN001 input contains only 190 stored epochs, or 95 minutes. The historical complete-EDF cohort is also separate from both the reserved EDF cohort and the archived NPZ evaluation.

The saved historical complete-EDF ensemble evaluation contains **3,773 epochs across four recordings**, with **71.96% accuracy and 69.37% macro F1**. It is a previously examined cohort and is not an independent replacement for the newly reserved evaluation.

The new model does not solve all staging errors: reserved-cohort N1 F1 remains **47.04%**. Recording grouping does not establish independence between people, and external-dataset validation remains outstanding. The research report records only two recordings for selection and two for calibration.

## How the integration works

### Saved evidence and provenance

`gui/scripts/prepare-ensemble.cjs` creates portable saved results from the completed research run. It checks matched row identities (`subject_id`, `epoch_index`, `timestamp_seconds`, and `true_label`), validates probability normalization and prediction consistency, recomputes classification metrics, and requires agreement with the checked-in research report. It exports reserved and historical cohorts separately.

Saved application evidence carries ensemble, previous raw, and previous refined labels without replacing the new model's probabilities with baseline probabilities. Provenance includes source-result and prediction hashes, model revision, ensemble selection/calibration metadata, cohort protocol, and limitations. The export contains reviewable result evidence; fitted estimators and raw EEG are not copied into the frontend evidence package.

### Fitted inference

The research inference entry point is `research/predict.py`. Its `predict_bundle` function loads the fitted selection, runs the frozen TinySleepNet, SeqSleepNet, and SleepTransformer backbones, applies active trained heads/experts, fuses selected outputs, and applies the saved temperature. Components with zero selected weight do not contribute to the final prediction. The trained temporal CNN received zero ensemble weight in the recorded experiment.

The predictor checks the recorded scikit-learn version, pretrained revision, and actual pretrained weight hashes before applying the fitted estimators. The pretrained revision is `fc362d1976a203f9bf47cd5072845615d573aae2`; the research implementation pins `physioex==2.0.7`. The saved environment records scikit-learn `1.6.1`. The application adapter preserves these fitted-environment requirements.

The application integration dispatches the selected model to the appropriate worker and records model identity in run settings and artifacts. The service uploads the adapter and a ZIP of the research source into the isolated remote run folder. The ensemble route occurs before the legacy worker imports TensorFlow, avoiding a TensorFlow requirement for ensemble inference.

The adapter verifies a committed SHA256 manifest for the fitted environment, selection, pretrained provenance, stacking estimator, hierarchical expert, and active trained heads before estimator deserialization. It prepares recorded NumPy, SciPy, pandas, scikit-learn, and PhysioEx versions under `/content/eeg_sleep_ensemble_runtime`, and requires the recorded PyTorch version. Model-weight revision and hashes are then checked by the research predictor. Other supporting runtime packages are installed as needed; this is a recorded core environment check, not a full lockfile of every transitive dependency.

The adapter reuses isolated run folders, progress, cancellation/recovery, and export infrastructure. `research/predict.py` now accepts an optional cancellation callback and checks it around each pretrained backbone. This preserves the fitted prediction algorithm while allowing the application to interrupt work between components. A fresh connected Colab run and cancellation/recovery during real ensemble inference have not been exercised in this verification session.

The live adapter emits model-aware JSON, prediction CSV, input audits, calibrated uncertainty, evaluation metrics, and sleep architecture measurements. A live ensemble run contains ensemble results; the three-method comparison is available in the packaged evaluations, where the old and new predictions are already aligned. The application does not implicitly rerun both models on every new recording.

### Input and time compatibility

The ensemble preprocessing follows the validated research path: HMC EDF plus scoring annotations, channel selection, physical units, author-matched filters and spectrograms, complete 30-second intervals, timestamps, and gap-aware context. Scoring annotations are currently required to identify the research evaluation intervals. Support for arbitrary unscored EDF files is a separate extension.

The previous NPZ path remains available through the previous model. Old saved runs remain readable, with their original cohort labels, timing assumptions, predictions, uncertainty, and profiles.

Invalid ensemble NPZ input and a missing matching `_sleepscoring.edf` are rejected before a run is queued. Project HMC examples use the configured EDF/scoring pair when present; if absent, the research source materializes the publisher-checksummed HMC pair. The ensemble supports fitted inference only. Training and the original preprocessing workflow remain associated with the previous model.

### Uncertainty and sleep measurements

The ensemble reports `1 - maximum calibrated probability`. This differs from the old evidential uncertainty and from descriptive deviation against a recording reference. N1/N2 refinement changes selected labels but does not provide a recalibrated five-class probability output for those labels.

Sleep-stage measurements use the selected model's predictions and original epoch timing. TST excludes Wake; sleep-stage percentages use TST. Gaps and unavailable time origins affect SOL, WASO, transitions, and fragmentation. Existing training-reference deviation boundaries were built for the previous pipeline. Ensemble deviation flags and z-scores remain unavailable because a compatible training-only reference has not been established. Historical baseline reference values are not automatically valid for the ensemble.

## Changed files and impact

The working-tree upgrade changes the following files. Generated evidence files are included as data, while the fitted model bundle remains in its existing research/Drive locations.

| File or area | Change and reason | Impact |
| --- | --- | --- |
| `gui/scripts/prepare-ensemble.cjs` | Validate and package completed ensemble and matched-baseline predictions | Makes previous/new evidence reviewable offline without retraining |
| `gui/data/ensemble/`, `gui/data/ensemble-historical/` | Portable results, predictions, provenance, separate cohorts, research summary, and fitted-bundle hash manifest | Enables the main saved ensemble experience and historical review; makes the expected fitted artifacts explicit |
| `gui/electron/store.cjs` | Model settings, default selection, and saved cohort discovery | Preserves old saved runs while introducing model-aware runs |
| `gui/electron/service.cjs` | Validate model/input compatibility, set bundle configuration, dispatch model-specific runs, upload research source, and check runtime requirements | Ensemble becomes the inference default; invalid NPZ/unpaired EDF work is rejected before queueing |
| `gui/pipeline/ensemble.py` | New fitted-inference adapter, bundle integrity checks, isolated dependencies, input audits, outputs, and sleep architecture | Connects the research model to existing application run infrastructure without retraining |
| `gui/pipeline/worker.py` | Dispatch ensemble before TensorFlow imports | Keeps the previous worker and selects the appropriate backend |
| `research/predict.py` | Optional cancellation callback around backbone inference | Allows application cancellation between model components without changing selected weights or prediction calculations |
| `gui/src/Ensemble.tsx` | New ensemble overview, model/dataset comparison, analysis selection, results, probabilities, artifacts, and measurements views | Shows current and previous details together and keeps cohort context visible |
| `gui/src/App.tsx`, `gui/src/types.ts` | Route ensemble versus previous views; expose model-aware settings and result types | New model becomes the main experience; previous architecture, datasets, results, and profiles remain inspectable |
| `gui/src/charts.tsx` | Configurable primary/comparison label fields and legend text | Hypnograms can overlay the ensemble and previous refined labels while preserving legacy charts |
| `gui/src/styles.css` | Refreshed dark/light palette, larger readable type, quieter cards, comparison layouts, focus styles, and mobile adaptation | Fresh appearance with readable evidence tables and a 390-pixel mobile layout |
| `gui/electron/main.cjs`, `gui/electron/report.cjs` | Model-aware prediction export and report rendering | Ensemble PDF/JSON/CSV/ZIP outputs keep model, cohort, uncertainty, and provenance context; legacy PDF remains available |
| `gui/tests/ensemble.test.cjs`, `gui/tests/test_ensemble.py` | Metric/row integrity, default selection, invalid input, report escaping, bundle tamper/missing-file checks, and adapter dispatch tests | Tests meaningful integration boundaries without requiring a GPU or retraining |
| `gui/tests/store.test.cjs`, `gui/tests/ui/ensemble.spec.ts`, `gui/tests/ui/workspace.spec.ts`, `gui/tests/ui/profiles.spec.ts` | Current/previous dataset checks and browser navigation, theme, responsive, and old-profile coverage | Protects new defaults and access to previous evidence |
| `gui/scripts/smoke-ensemble-desktop.cjs`, `gui/scripts/smoke-desktop.cjs` | Native ensemble smoke workflow with isolated app data; existing desktop entry point delegates to it | Verifies desktop loading, analysis setup, navigation, reports, exports, bridge, and shutdown |
| `gui/README.md` | Updated model/default/input, comparison, and verification documentation | Documents the revised application workflow and remaining connected-runtime check |
| `docs/FRONTEND_MODEL_UPGRADE.md` | This report | Explains previous/new behavior, rationale, implementation, limits, and verification |

## Verification and evidence

### Existing research evidence, predating this upgrade

The checked-in research report and README record a fitted-bundle replay of SN009: **901 of 901 predictions reproduced**, maximum absolute probability error **`1.11e-16`**, without retraining. They also record a Colab research suite with 19 passes and one local-artifact-dependent skip, local coverage of that check, and 14 passing existing Linux Python tests. These results establish research reproducibility; they are not an end-to-end test of the upgraded application.

### Application upgrade checks

| Check | Current evidence |
| --- | --- |
| Portable saved-cohort metric and row-alignment validation | Passed. All **21,710** exported ensemble predictions and all five probabilities match the source exports exactly; every matched-baseline row is aligned. Aggregate accuracy/macro F1 reproduce the source report. |
| Frontend TypeScript and production build | Passed through `npm run check` (TypeScript and Vite production build). |
| Node unit/integration tests | **21 passed** through `npm run check`. Covers portable data, defaults, model/input validation, provenance, and report escaping alongside existing checks. |
| GUI Python suite under WSL | **20 passed**: 14 original checks and 6 ensemble checks covering modified/missing artifacts, trusted-manifest matching, dispatch before TensorFlow imports, exact PyTorch-version rejection, and mocked adapter inference through metrics, calibration, prediction CSV, and run-data output without reference profiles, including cancellation callback wiring. |
| Browser flows and responsive presentation | **7 Playwright tests passed**, covering ensemble/previous navigation, comparison views, dark/light themes, old reference profiles, and mobile layout at **390 pixels**. |
| Electron desktop verification | `npm run test:desktop` passed. Loaded current **17,937** and previous **3,109** epoch evidence, confirmed ensemble default, opened setup when offline, navigated SN009's **901** epochs, verified exports, exercised the Windows-to-WSL bridge, and closed during discovery without a lifecycle error. |
| Connected Colab ensemble execution through the application | **Not exercised.** `node scripts/check-runtime.cjs` reported configured session `eeg-sleep-studio-test` inactive and **no available sessions**. This prevents a fresh GPU replay through the app in this session. |
| Existing saved-run and legacy-pipeline compatibility | Passed local data, browser, Python, and native checks for archived evidence and previous profiles. Fresh legacy inference was not rerun. |
| Export model/cohort/uncertainty provenance | Passed native generation of ensemble and baseline PDFs, plus ensemble JSON, prediction CSV, and ZIP. JSON model identity and ZIP `desktop_run.json` were checked. |

These are the successful checks reported for this upgrade on 6 December 2026, through the validation run recorded here. They do not certify changes made after that run. No new model training or fresh GPU inference was performed for these checks.

Native verification artifacts are local and ignored by Git:

- `gui/.runtime/desktop-ensemble-check/ensemble-report.pdf` and `baseline-report.pdf`.
- `gui/.runtime/desktop-ensemble-check/ensemble.json`, `ensemble.csv`, and `ensemble.zip`.
- `gui/.runtime/screenshots/native-ensemble-results.png`, `ensemble-dark.png`, `ensemble-light.png`, `ensemble-mobile.png`, and `ensemble-model-comparison.png`.

The bridge check reported Python **3.14.4** in WSL. This demonstrates desktop bridge communication; it is separate from the recorded Colab model dependency environment.

## Source evidence

- `research/reports/pretrained-v1.json`: authoritative selected ensemble, matched baselines, environment, cohort, provenance, and replay evidence.
- `research/README.md`: experiment interpretation, matched comparison, reproduction workflow, and limitations.
- `research/predict.py`: fitted-bundle inference and environment/weight validation.
- `refinement_artifacts/verified/overall_metrics.json`: archived 3,109-epoch NPZ raw/refined metrics.
- `gui/README.md` at comparison commit `f17ceab`: previous frontend workflow, input requirements, uncertainty, and reference-profile semantics.

## Remaining boundaries

### Interactive pipeline explanation

Model details now opens with a six-step pipeline explorer. The current ensemble and previous SCFormer-U each have their own selectable sequence. The visuals show the three parallel frozen backbones, fitted heads and hierarchical experts, the actual six nonzero ensemble weights and calibration temperature, and one saved evaluated epoch's final probabilities. The previous-model view illustrates its encoder and N1/N2-only refinement route. Keyboard operation and a 390-pixel layout are covered by two additional browser tests: **9 browser tests now pass**, alongside the production build and 21 Node tests. These diagrams explain saved model behavior; clicking them does not execute inference.

### White and light-blue appearance

After checkpoint `29ce12b`, the requested visual direction changes the default to white surfaces, pale blue selections and action buttons, readable blue accents, and softly tinted input areas. The dark-mode option uses the same blue accent family. Existing settings migrate once to the new light appearance without changing runtime, checkpoint, or dataset paths; later explicit theme choices remain saved. Signal and prediction traces follow the active accent while sleep-stage colors retain their distinct meanings. The model, fitted weights, inputs, evaluation results, and inference behavior are unchanged by this appearance update.

The appearance update passes the production build, **22 Node tests** (including settings migration and saved theme preferences), and **9 browser tests**. Browser verification covers the default light theme, optional dark theme, pipeline interactions, button text color, and narrow-screen layouts. This appearance change remains separate from the committed integration checkpoint.

This upgrade promotes an existing research model into the application. External validity, clinical diagnosis, healthy-population norms, repeated-person independence, and general unannotated-EDF support remain outside the established evidence. Local application checks pass. A fresh application-to-Colab inference replay, including cancellation/recovery during actual ensemble inference, remains the outstanding connected-runtime verification step.
