// Compare a disposable run.sh instance with the frozen WKWebView evidence.
const {spawn} = require('node:child_process');
const fs = require('node:fs');
const assert = require('node:assert/strict');
const dir = fs.mkdtempSync('/tmp/lt-preview-chrome-');
const chrome = spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
 ['--headless=new','--disable-gpu','--no-first-run','--disable-background-networking',
  '--disable-component-update','--no-default-browser-check','--remote-debugging-port=0',
  `--user-data-dir=${dir}`,'about:blank'], {stdio:'ignore'});
const delay = ms => new Promise(r=>setTimeout(r,ms));
(async()=>{
 let targets;
 for(let i=0;i<60;i++){try{const port=parseInt(fs.readFileSync(dir+'/DevToolsActivePort','utf8'));targets=await(await fetch('http://127.0.0.1:'+port+'/json/list')).json();break;}catch{await delay(150);}}
 assert.ok(targets, 'Chrome started');
 const ws = new WebSocket(targets.find(t=>t.type==='page').webSocketDebuggerUrl);
 await new Promise(r=>ws.addEventListener('open',r,{once:true}));
 let id=0;const pending=new Map();
 ws.addEventListener('message',e=>{const msg=JSON.parse(e.data);if(msg.id){const p=pending.get(msg.id);pending.delete(msg.id);msg.error?p.reject(msg.error):p.resolve(msg.result);}});
 const call=(method,params={})=>new Promise((resolve,reject)=>{const n=++id;pending.set(n,{resolve,reject});ws.send(JSON.stringify({id:n,method,params}));});
 const evaluate=async expression=>{const r=await call('Runtime.evaluate',{expression,returnByValue:true});if(r.exceptionDetails)throw Error(r.exceptionDetails.text);return r.result.value;};
 const waitFor=async expression=>{for(let n=0;n<150;n++){if(await evaluate(expression))return;await delay(200);}throw Error('Timed out: '+expression);};
 const navigate=async url=>{await call('Page.navigate',{url});await waitFor("document.readyState==='complete'");};
 const screenshot=async path=>fs.writeFileSync(path,Buffer.from((await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:true})).data,'base64'));
 await call('Page.enable');await call('Runtime.enable');
 await call('Emulation.setDeviceMetricsOverride',{width:1400,height:1050,deviceScaleFactor:1,mobile:false});
 await call('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});

 const [evidence,base]=process.argv.slice(2);
 const read=name=>fs.readFileSync(evidence+'/'+name,'utf8');
 const normalize=s=>s.replace(/\s+/g,' ').trim();
 for(let i=0;i<2;i++){
   await navigate(base+'/');
   await waitFor("document.querySelectorAll('.database-card').length===2");
   assert.equal(await evaluate("document.querySelector('#app-version').textContent"), JSON.parse(read('checks.json')).display_version);
   if (!i) {
     await call('Emulation.setScriptExecutionDisabled',{value:true});
     await call('Emulation.setDeviceMetricsOverride',{width:390,height:900,deviceScaleFactor:1,mobile:false});
     assert.ok(await evaluate("document.documentElement.scrollWidth<=innerWidth"));
     await screenshot(evidence+'/version-narrow.png');
     await call('Emulation.setDeviceMetricsOverride',{width:1400,height:1050,deviceScaleFactor:1,mobile:false});
     await call('Emulation.setScriptExecutionDisabled',{value:false});
   }
   await evaluate(`document.querySelectorAll('.database-card button')[${i}].click()`);
   await waitFor("!!document.querySelector('.headline') && !!window.Chart && !!Chart.getChart(document.querySelector('canvas'))");
   assert.equal(await evaluate("document.querySelector('.headline').innerText"),JSON.parse(read('checks.json'))['total_'+i]);
   const allocation=await evaluate(`({
       table: document.querySelector('[data-chart=allocation]').parentNode.querySelector('table').innerText,
       labels: Chart.getChart(document.querySelector('canvas')).data.labels,
       series: Chart.getChart(document.querySelector('canvas')).data.datasets.map(d=>d.data)})`);
   const expected=JSON.parse(read('allocation-'+i+'.json'));
   assert.equal(normalize(allocation.table),normalize(expected.table));
   assert.deepEqual(allocation.series,expected.series);
   assert.deepEqual(allocation.labels,expected.labels);
   assert.ok(await evaluate("Chart.getChart(document.querySelector('canvas')).options.animation===false"));
   await screenshot(evidence+'/chrome-overview-'+i+'.png');
   if (!i) {
     await call('Emulation.setScriptExecutionDisabled',{value:true});
     await call('Emulation.setDeviceMetricsOverride',{width:390,height:900,deviceScaleFactor:1,mobile:false});
     await evaluate("document.querySelector('#rebalance-link').click()");
     await waitFor("!!document.querySelector('#source')");
     await evaluate("document.querySelector('#to1').value='p3';document.querySelector('#amount1').value='100.001';document.querySelector('#preview-moves').click()");
     await waitFor("document.activeElement.id==='amount1' && !!document.querySelector('#amount1-error')");
     await evaluate("document.querySelector('#amount1').value='100';document.querySelector('#preview-moves').click()");
     await waitFor("document.querySelector('#after-total')?.innerText.includes('2,030,100.00')");
     assert.ok(await evaluate("document.documentElement.scrollWidth<=innerWidth"));
     await screenshot(evidence+'/rebalance-no-js.png');
     await call('Emulation.setDeviceMetricsOverride',{width:1400,height:1050,deviceScaleFactor:1,mobile:false});
     await call('Emulation.setScriptExecutionDisabled',{value:false});
     await evaluate("document.querySelector('#return-overview').click()");
     await waitFor("!!document.querySelector('.headline')");
   }
   await evaluate("document.querySelector('.sidebar a[href$=\"/holdings\"]').click()");
   await waitFor("!!document.querySelector('#investments-heading')");
   assert.equal(normalize(await evaluate("document.querySelector('table').innerText")),normalize(read('holdings-'+i+'.txt')));
   await screenshot(evidence+'/chrome-holdings-'+i+'.png');
 }
 console.log('Browser parity passed for both totals, allocation tables, chart series and labels, dated holdings, buckets and stale/missing states. Chrome reduced motion passed.');
 ws.close();
})().catch(e=>{console.error(e);process.exitCode=1;}).finally(()=>{chrome.kill();setTimeout(()=>fs.rmSync(dir,{recursive:true,force:true}),500);});
