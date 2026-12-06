// Native Electron verification with isolated application data; never allocates Colab.
const path=require('node:path');const fs=require('node:fs');const {_electron}=require('playwright');
const {unzipSync}=require('fflate');
const root=path.resolve(__dirname,'..'),directory=path.join(root,'.runtime/desktop-ensemble-check');
fs.mkdirSync(directory,{recursive:true});
(async()=>{
 const env={...process.env,SLEEP_DATA_DIR:directory};delete env.ELECTRON_RUN_AS_NODE;
 const app=await _electron.launch({args:[root],cwd:root,env,timeout:60000});let diagnostics='';
 app.process().stderr.on('data',v=>diagnostics+=v);
 try{
  const page=await app.firstWindow();await page.getByRole('heading',{name:'Your sleep research workspace'}).waitFor();
  const data=await page.evaluate(()=>window.sleep.bootstrap());
  if(!data.desktop||data.current.predictions.length!==17937||data.baseline.predictions.length!==3109)throw new Error('Native model evidence did not load');
  console.log('Native Electron loaded the current 17,937-epoch cohort and previous 3,109-epoch experiment.');
  await page.getByRole('button',{name:'Data & Run',exact:true}).click();
  if(await page.getByRole('combobox',{name:'Analysis model'}).inputValue()!=='ensemble-v1')throw new Error('Ensemble is not the default');
  await page.getByRole('button',{name:'Set up Colab',exact:true}).click();await page.getByRole('heading',{name:'Connection & settings',exact:true}).waitFor();
  console.log('Offline ensemble analysis opens runtime setup.');
  await page.getByRole('button',{name:'Overview',exact:true}).click();await page.getByRole('button',{name:'Open SN009 results',exact:true}).click();
  await page.getByRole('button',{name:'EEG & hypnogram',exact:true}).click();await page.getByText('1 / 901',{exact:true}).waitFor();
  await page.getByRole('button',{name:'Next epoch'}).click();await page.getByText('2 / 901',{exact:true}).waitFor();
  await page.screenshot({path:path.join(root,'.runtime/screenshots/native-ensemble-results.png'),fullPage:true});
  for(const id of ['ensemble','baseline']){
   const file=path.join(directory,id+'-report.pdf');await app.evaluate(({dialog},file)=>{dialog.showSaveDialog=async()=>({canceled:false,filePath:file});},file);
   await page.evaluate(id=>window.sleep.exportPdf(id),id);
   if(!fs.readFileSync(file).subarray(0,4).equals(Buffer.from('%PDF')))throw new Error('PDF export failed: '+id);
  }
  for(const format of ['json','artifact','zip']){
   const file=path.join(directory,'ensemble.'+(format==='artifact'?'csv':format));
   await app.evaluate(({dialog},file)=>{dialog.showSaveDialog=async()=>({canceled:false,filePath:file});},file);
   await page.evaluate(format=>window.sleep.exportRun('ensemble',format,format==='artifact'?'ensemble_predictions.csv':undefined),format);
   if(format==='json'&&JSON.parse(fs.readFileSync(file)).result.model_id!=='ensemble-v1')throw new Error('JSON provenance missing');
   if(format==='artifact'&&!fs.readFileSync(file,'utf8').startsWith('subject_id,'))throw new Error('Prediction CSV export failed');
   if(format==='zip'&&!unzipSync(fs.readFileSync(file))['desktop_run.json'])throw new Error('ZIP provenance missing');
  }
  console.log('Native current/previous PDF reports and ensemble JSON, CSV, ZIP exports passed.');
  const {Bridge}=require('../electron/bridge.cjs');const bridge=new Bridge(root);
  try{const distros=await bridge.distributions();await bridge.start({distro:distros[0]||'Ubuntu'});const hello=await bridge.request('hello');console.log('Windows → WSL bridge: Python '+hello.python);}finally{bridge.close();}
  await page.evaluate(()=>{window.sleep.discover().catch(()=>{});});
 }finally{await app.close();}
 if(/Error occurred in handler|DEP0190|Bridge reconfigured/.test(diagnostics))throw new Error('Native lifecycle error: '+diagnostics);
 console.log('Native navigation, exports, WSL bridge and close-during-discovery checks passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
