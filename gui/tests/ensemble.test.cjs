const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const {EventEmitter}=require('node:events');
const {Store,csv,validateSettings}=require('../electron/store.cjs');
const {Service,validateOptions}=require('../electron/service.cjs');
const {report}=require('../electron/report.cjs');
const project=path.resolve(__dirname,'../..'),store=new Store(project,os.tmpdir());

test('ensemble export reproduces source metrics and matches every baseline epoch',()=>{
 const summary=store.bootstrap().research;
 for(const [id,partition,n] of [['ensemble','locked_test',17937],['ensemble-historical','historical_test',3773]]) {
  const run=store.run(id),original=csv(fs.readFileSync(store.artifactFile(id,'ensemble_predictions.csv'),'utf8')),previous=csv(fs.readFileSync(store.artifactFile(id,'matched_baseline_predictions.csv'),'utf8'));
  assert.equal(run.predictions.length,n);assert.equal(new Set(run.predictions.map(r=>r.subject_id+':'+r.epoch_index)).size,n);
  const expected=summary.scores[partition].selected_ensemble.metrics;
  assert.ok(Math.abs(run.metrics.ensemble.accuracy-expected.accuracy)<1e-12);
  assert.ok(Math.abs(run.metrics.ensemble.macro_f1-expected.macro_f1)<1e-12);
  assert.ok(Math.abs(run.metrics.refined.accuracy-summary.matched_baseline.scores[partition].refined_labels.accuracy)<1e-12);
  run.predictions.forEach((r,i)=>{
   assert.equal(r.ensemble_prediction,original[i].prediction);assert.equal(r.refined_prediction,previous[i].refined_prediction);
   for(const key of ['subject_id','epoch_index','timestamp_seconds','true_label'])assert.equal(r[key],previous[i][key]);
   for(const key of ['prob_Wake','prob_N1','prob_N2','prob_N3','prob_REM'])assert.equal(r[key],original[i][key]);
   assert.ok(r.confidence>=0&&r.confidence<=1);assert.equal(r.uncertainty,1-r.confidence);
  });
  assert.equal(run.profiles.length,0);assert.equal(run.result.reference_available,false);
 }
});
test('the default is the ensemble and previous experiment stays independently readable',()=>{
 const data=store.bootstrap();assert.equal(data.settings.modelId,'ensemble-v1');assert.equal(data.current.manifest.id,'ensemble');assert.equal(data.baseline.predictions.length,3109);
 assert.equal(data.current.variants.ensemble.confusion.flatMap(r=>['Wake','N1','N2','N3','REM'].map(k=>r[k])).reduce((a,b)=>a+b,0),17937);
 assert.equal(data.runs.filter(r=>r.kind==='baseline').length,3);
});
test('model validation rejects unknown models and prevents ensemble training',()=>{
 assert.equal(validateOptions({}).modelId,'ensemble-v1');assert.equal(validateOptions({kind:'training'}).modelId,'scformer-v1');
 assert.equal(validateOptions({refinement:true}).refinement,false);
 assert.throws(()=>validateOptions({modelId:'unknown'}));assert.throws(()=>validateOptions({kind:'training',modelId:'ensemble-v1'}));
 assert.throws(()=>validateSettings({ensemblePath:'/content/../unsafe'}));assert.throws(()=>validateSettings({modelId:'unknown'}));
});
test('ensemble job rejects NPZ input and missing scoring before queueing work',async()=>{
 const directory=fs.mkdtempSync(path.join(os.tmpdir(),'sleep-ensemble-'));const actual=new Store(project,directory);actual.init();
 const bridge=new EventEmitter();bridge.close=()=>{};const service=new Service(actual,bridge);service.connection.state='ready';service.processQueue=()=>{};
 try {
  await assert.rejects(service.startRun({source:'drive',driveFiles:['/content/drive/MyDrive/input.npz']}),/EDF signals/);
  await assert.rejects(service.startRun({source:'drive',driveFiles:['/content/drive/MyDrive/input.edf']}),/matching/);
  const run=await service.startRun({source:'project',recordings:['SN009']});
  const config=actual.json(path.join(actual.runsRoot,run.id,'config.json'));
  assert.equal(config.settings.modelId,'ensemble-v1');assert.ok(config.inputs[0].path.endsWith('/SN009.edf'));assert.ok(config.inputs[0].scoringPath.endsWith('_sleepscoring.edf'));
  assert.equal(config.refinement,null);assert.deepEqual(config.reference,[]);assert.ok(config.ensembleHashes['selection.json']);
 }finally{service.close();fs.rmSync(directory,{recursive:true,force:true});}
});
test('ensemble report uses the correct uncertainty definition and escapes text',()=>{
 const run=store.run('ensemble');run.manifest.name='<script>bad</script>';const html=report(run);
 assert.ok(html.includes('&lt;script&gt;bad'));assert.ok(!html.includes('<script>'));assert.ok(html.includes('1 minus maximum calibrated probability'));
 assert.ok(html.includes('0.8204'));assert.ok(html.includes('deviation levels and z-scores are unavailable'));
});
