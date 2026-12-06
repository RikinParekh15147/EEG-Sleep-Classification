// Export reviewable, portable UI evidence; never copy fitted estimators or EEG files.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const {csv, STAGES} = require('../electron/store.cjs');
const root = path.resolve(__dirname, '../..');
const source = path.resolve(process.argv[2] || path.join(root, 'research/runs/pretrained-v1'));
const summary = JSON.parse(fs.readFileSync(path.join(root, 'research/reports/pretrained-v1.json')));
if(crypto.createHash('sha256').update(fs.readFileSync(path.join(source,'results.json'))).digest('hex')!==summary.source_results_sha256)throw new Error('Research run differs from the committed summary');
function metrics(truth, predictions) {
  const matrix = STAGES.map(()=>STAGES.map(()=>0));
  truth.forEach((t,i)=>matrix[t][predictions[i]]++);
  const n=truth.length, support=matrix.map(r=>r.reduce((a,b)=>a+b,0));
  const predicted=STAGES.map((_,i)=>matrix.reduce((s,r)=>s+r[i],0));
  const report=STAGES.map((stage,i)=>{const precision=predicted[i]?matrix[i][i]/predicted[i]:0,recall=support[i]?matrix[i][i]/support[i]:0;return {stage,precision,recall,'f1-score':precision+recall?2*precision*recall/(precision+recall):0,support:support[i]};});
  const accuracy=matrix.reduce((s,r,i)=>s+r[i],0)/n,expected=support.reduce((s,v,i)=>s+v*predicted[i],0)/n**2;
  return {metrics:{accuracy,balanced_accuracy:report.filter(r=>r.support).reduce((s,r)=>s+r.recall,0)/support.filter(Boolean).length,macro_f1:report.reduce((s,r)=>s+r['f1-score'],0)/5,weighted_f1:report.reduce((s,r)=>s+r['f1-score']*r.support,0)/n,cohen_kappa:(accuracy-expected)/(1-expected),test_epochs:n},report,confusion:matrix.map((r,i)=>Object.fromEntries([['stage',STAGES[i]],...STAGES.map((s,j)=>[s,r[j]])]))};
}
function write(file,value){fs.mkdirSync(path.dirname(file),{recursive:true});fs.writeFileSync(file,JSON.stringify(value));}
for(const [partition,id] of [['locked_test','ensemble'],['historical_test','ensemble-historical']]) {
  const file=path.join(source,partition+'_predictions.csv'),matched=path.join(source,partition+'_matched_baseline.csv');
  const rows=csv(fs.readFileSync(file,'utf8')),baseline=csv(fs.readFileSync(matched,'utf8'));
  if(rows.length!==baseline.length)throw new Error('Matched epoch counts differ');
  rows.forEach((row,i)=>{
    const previous=baseline[i];
    if(['subject_id','epoch_index','timestamp_seconds','true_label'].some(k=>row[k]!==previous[k]))throw new Error('Matched epoch alignment differs');
    const values=STAGES.map(s=>row['prob_'+s]);
    if(values.some(v=>!Number.isFinite(v)||v<0)||Math.abs(values.reduce((a,b)=>a+b,0)-1)>1e-6||values.indexOf(Math.max(...values))!==row.prediction)throw new Error('Invalid ensemble probabilities');
    row.ensemble_prediction=row.prediction;delete row.prediction;
    row.raw_prediction=STAGES.map(s=>previous['prob_'+s]).indexOf(Math.max(...STAGES.map(s=>previous['prob_'+s])));
    row.refined_prediction=previous.refined_prediction;
    row.confidence=Math.max(...values);row.uncertainty=1-row.confidence;
  });
  const truth=rows.map(r=>r.true_label),variants=Object.fromEntries(['ensemble','raw','refined'].map(key=>[key,metrics(truth,rows.map(r=>r[key+'_prediction']))]));
  const expected=summary.scores[partition].selected_ensemble.metrics;
  if(!Number.isFinite(expected.accuracy)||!Number.isFinite(expected.macro_f1)||Math.abs(variants.ensemble.metrics.accuracy-expected.accuracy)>1e-12||Math.abs(variants.ensemble.metrics.macro_f1-expected.macro_f1)>1e-12)throw new Error('Export differs from verified report');
  const bins=Array.from({length:10},(_,i)=>{const group=rows.filter(r=>Math.min(9,Math.floor(r.confidence*10))===i);return {upper:(i+1)/10,count:group.length,accuracy:group.length?group.filter(r=>r.ensemble_prediction===r.true_label).length/group.length:null,mean_confidence:group.length?group.reduce((s,r)=>s+r.confidence,0)/group.length:null};});
  let errors=0;const risk=[...rows].sort((a,b)=>a.uncertainty-b.uncertainty).map((r,i)=>{errors+=r.ensemble_prediction!==r.true_label;return {coverage:(i+1)/rows.length,risk:errors/(i+1)};}).filter((_,i)=>i%Math.max(1,Math.floor(rows.length/150))===0||i===rows.length-1);
  const result={model_id:'ensemble-v1',model_name:'Pretrained sleep ensemble',partition,epoch_protocol:summary.cohort.epoch_protocol,uncertainty_definition:'1 − maximum calibrated probability',reference_available:false,pretrained_revision:summary.environment.hf_revision,selection:summary.selection,limitations:summary.limitations,source_results_sha256:summary.source_results_sha256,predictions_sha256:crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex'),matched_baseline_sha256:crypto.createHash('sha256').update(fs.readFileSync(matched)).digest('hex'),calibration:expected};
  const recordingIds=[...new Set(rows.map(r=>r.subject_id))];
  const data={manifest:{id,name:partition==='locked_test'?'Pretrained ensemble · reserved cohort':'Pretrained ensemble · historical EDF cohort',kind:'baseline',status:'completed',createdAt:'2026-12-04T09:47:13Z',sourceRun:'20261204T094713Z',recordings:recordingIds,step:'Verified saved evaluation',progress:100,modelId:'ensemble-v1'},result,metrics:Object.fromEntries(Object.entries(variants).map(([key,v])=>[key,v.metrics])),variants,predictions:rows,profiles:[],reference:[],biomarkers:[],rawReport:variants.raw.report,refinedReport:variants.refined.report,confusion:variants.raw.confusion,refinedConfusion:variants.refined.confusion,calibration:expected,calibrationBins:bins,riskCoverage:risk,training:[],signals:{}};
  const destination=path.join(root,'gui/data',id);write(path.join(destination,'run-data.json'),data);
  fs.copyFileSync(file,path.join(destination,'ensemble_predictions.csv'));
  fs.copyFileSync(matched,path.join(destination,'matched_baseline_predictions.csv'));
  write(path.join(destination,'provenance.json'),result);
  console.log(id+': verified '+rows.length+' aligned epochs, accuracy '+variants.ensemble.metrics.accuracy);
}
write(path.join(root,'gui/data/ensemble/research-summary.json'),summary);
const bundleFiles=['environment.json','selection.json','pretrained_provenance.json','frozen_model_stacking.joblib','hierarchical_experts.joblib','head_sleeptransformer-phan.joblib','head_tinysleepnet-supratak.joblib'];
write(path.join(root,'gui/data/ensemble/bundle-manifest.json'),Object.fromEntries(bundleFiles.map(name=>[name,crypto.createHash('sha256').update(fs.readFileSync(path.join(source,name))).digest('hex')])));
