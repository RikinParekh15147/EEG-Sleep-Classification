# Pretrained sleep-staging experiments

This branch keeps research outputs separate from the verified HMC-N1N2-20261007 results and the Sleep Studio default model.

## Completed GPU experiment

Run `20261204T094713Z` trained new heads, specialist classifiers, and a temporal CNN around three frozen pretrained backbones. Model selection used two validation recordings; the other two calibrated probabilities. The selected ensemble was then evaluated on **20 newly reserved recordings, totaling 17,937 epochs**.

| Method on the same reserved EDF epochs | Accuracy | Macro F1 |
| --- | ---: | ---: |
| Retained SCFormer-U | 66.96% | 64.28% |
| Retained model with N1/N2 refinement | 67.86% | 64.69% |
| Strongest individual trained head, SleepTransformer | 78.89% | 76.25% |
| Validation-selected pretrained ensemble | **82.04%** | **77.88%** |

The ensemble gains **14.18 accuracy percentage points** and **13.19 macro-F1 percentage points** over the matched refined baseline. The paired recording-bootstrap 95% interval for the accuracy gain is **+10.33 to +18.77 points**. Individual model comparisons are descriptive; model selection was frozen before examining the reserved cohort. The trained TCN received zero ensemble weight during validation selection.

N1 remains difficult: its reserved-cohort F1 is **47.04%**. External-dataset validation and repeated-person independence remain unresolved. These complete-EDF results do not replace the archived 3,109-epoch NPZ experiment.

The fitted bundle reproduced **all 901 SN009 predictions**, with maximum absolute probability error `1.11e-16`, without retraining. Colab ran 20 research tests with 19 passing and one local-artifact-dependent check skipped; the local suite covered that check. The existing 14 Linux Python tests also passed.

See [the generated experiment report](reports/pretrained-v1.json). The downloaded fitted models, probability exports, audit records, and test log are under the ignored local directory `runs/pretrained-v1`. Durable copies are in `Sleep_Health_Profiling/Features/pretrained_ensemble/20261204T094713Z` on the authorized Drive. Sleep Studio now defaults to this fitted ensemble and preserves the previous implementation for comparison; see the [application upgrade report](../docs/FRONTEND_MODEL_UPGRADE.md). Local interface and export verification is separate from a fresh connected-runtime GPU replay, which remains pending.

## Implemented experiments

- Spectral logistic regression, Extra Trees, context boosting, and soft coarse Wake/REM/NREM plus N1/N2/N3 experts.
- Recording-grouped out-of-fold stacking, validation-only soft-voting weights, and temperature calibration on separate validation recordings.
- Pinned external TinySleepNet, SeqSleepNet, and SleepTransformer checkpoints from [PhysioEx](https://github.com/guidogagl/physioex) and [the authors' model repository](https://huggingface.co/4rooms/physioex).
- Training of new linear classifier heads on pretrained embeddings, specialist heads, and a small temporal CNN on frozen external-model probabilities. The pretrained backbones are not fine-tuned.
- Complete EDF annotation alignment, author-matched filtering and spectrograms in microvolts, two EEG derivations, gap-aware sequence voting, input hashes, and quality flags. Public HMC v1.1 inputs are cached on Colab's local disk and checked against the publisher's SHA256 manifest.
- A 20-recording cohort reserved before training, recording-level bootstrap comparisons, calibration and error-detection metrics, and errors in derived sleep measurements.

The checkpoint revision is `fc362d1976a203f9bf47cd5072845615d573aae2`. Its actual configs identify TinySleepNet pretraining on Sleep-EDF, SeqSleepNet on MASS, and SleepTransformer on SHHS. Configs and weight hashes are saved in each run. The package implementation is pinned to `physioex==2.0.7`.

## Local feature experiment

Use Python 3.11 or newer and install `research/requirements.txt` in an isolated environment. From the repository root:

```powershell
python -m unittest discover -s research/tests -v
python -m research.feature_experiment --output research/runs/spectral-v1
```

The runner refuses to overwrite a completed output folder. It reads the verified CSVs, without changing the source data. Train/validation/test recording IDs must be disjoint. Validation recordings sorted by ID alternate between model selection and probability calibration. Stacking uses four recording-grouped training folds. Offline context spans two epochs on each side and resets at recording boundaries or gaps.

The initial feature experiment reached **58.99% accuracy and 59.73% macro F1** on the historical 3,109 epochs. The documented N1/N2 refinement has **59.34% accuracy and 59.51% macro F1**. The feature ensemble has not established an overall improvement: accuracy is slightly lower, and the small macro-F1 difference needs broader validation. The historical four-recording test cohort has already been examined during earlier development.

## Colab GPU experiment

Select a **T4 GPU**, connect the runtime, and mount your project Drive:

```python
from google.colab import drive
drive.mount('/content/drive')
```

The expected project folder is `/content/drive/MyDrive/Sleep_Health_Profiling`. It supplies the retained checkpoint and durable experiment output. Raw inputs come from the exact public [HMC v1.1 release](https://physionet.org/content/hmc-sleep-staging/1.1/), cached under `/content/eeg_verified_hmc` and verified against its SHA256 manifest. This avoids slow Drive reads and incomplete recursive mirror downloads without changing the original files. Package dependencies are installed only under `/content/eeg_ensemble_dependencies`.

From the local repository, build the source payload:

```powershell
python research/bundle_source.py
```

Use the existing authenticated Colab CLI to attach `research/colab_attach.py` to the single user-connected runtime. Execute the generated `research/remote_payload.py` using `colab exec -f`; the payload carries source and split metadata, never credentials or EEG recordings. It launches a detached worker, verifies the research tests, and saves logs, predictions, fitted heads, the temporal checkpoint, and results under a new `Features/pretrained_ensemble/<UTC timestamp>` Drive directory. `research/check_remote.py` reads only that run's status and recent logs.

The runner fits models using the original 16 training recording IDs, selects models using two original validation recordings, and calibrates using the other two. Twenty additional HMC recording IDs are reserved from the publisher manifest before fitting. Other recordings remain unused. Only after `selection.json` is written are historical and newly reserved test recordings evaluated. The old NPZ experiment and the new complete-EDF experiment have different epoch denominators, especially for SN001, and must not be directly compared. A separate process evaluates the retained checkpoint and its fitted N1/N2 refiner on the exact same new EDF epochs and exports matched baseline comparisons.

## Limits and unfinished work

Recording grouping does not establish independence between people; repeated-person metadata is not supplied. Validation and calibration each contain only two recordings. The raw-EDF experiment changes both inputs and models, so an archived-NPZ score alone is not a matched baseline; the completed experiment therefore also evaluated a matched baseline. EOG/EMG fusion, full-backbone fine-tuning, additional training recordings, external-dataset evaluation, and fresh GPU replay through Sleep Studio remain separate work. No clinical interpretation follows from these research outputs.

Stop the research runtime after results have been saved; do not leave an idle GPU allocated.

## Reuse the fitted ensemble

In the same recorded Colab dependency environment, apply the exported bundle to an HMC recording:

```bash
python -m research.predict --bundle /path/to/completed/run --recording SN009 --output /content/SN009_replay.csv
python -m research.verify_bundle --bundle /path/to/completed/run
```

Prediction uses the scoring file only to align complete annotated intervals; the scoring labels are not inputs to the ensemble. The exported CSV contains stage probabilities and predictions. The replay check requires identical epoch timing, identical predicted labels, and at most `1e-6` absolute probability difference from the original model output. Loading fitted scikit-learn estimators requires the recorded scikit-learn version.
