/* (C) Copyright 2026, by Ross Richardson
 * Boot the actual hosted bundle with fictional aggregates and no network server.
 * Catch packaging/runtime failures before the native PostgreSQL/Chromium proof.
 * @author ross richardson
 */
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const {test}=require('node:test');
const build=process.env.SIMPATHS_VISUALISER_TEST_BUILD,dependencies=process.env.SIMPATHS_VISUALISER_DEPENDENCIES;
if(!build||!dependencies)throw Error('Set SIMPATHS_VISUALISER_TEST_BUILD and SIMPATHS_VISUALISER_DEPENDENCIES');
const {JSDOM,VirtualConsole}=require(path.join(dependencies,'jsdom'));
const row=(scenario,value)=>({year:2019,scenario,module:'Health',variable:'Mental Component Summary (MCS)',
  variable_value:'Continuous Mean',stratifier:'Overall',stratifier_value:'Overall',metric_type:'mean',
  n_runs:3,total_sample:300,min_sample:100,mean_sample:100,mean_value:value,sd_value:1,lower_ci:value-1,upper_ci:value+1,
  paired_mean_delta:scenario==='baseline'?null:value-40,paired_lower_ci:scenario==='baseline'?null:value-41,
  paired_upper_ci:scenario==='baseline'?null:value-39,paired_n_runs:scenario==='baseline'?0:3});
async function waitFor(check){
  const until=Date.now()+5000;
  while(!check()){
    if(Date.now()>until)throw Error('Fictional bundle did not render in time');
    await new Promise(resolve=>setTimeout(resolve,10));
  }
}
const manifest=JSON.parse(fs.readFileSync(path.join(build,'build.json'),'utf8'));
const editions=manifest.historical_editions ?? (manifest.historical?[manifest.historical]:[]);
for(const edition of [null,...editions])for(const included of [true,false]){
  test('an experiment opens directly in the '+(edition?edition.revision.slice(0,8):'current')+' reader with a '+(included?'combined':'separate')+' catalogue',async()=>{
    const {fixture}=await import('./portable_fixture.mjs');
    const experiment='00000000-0000-4000-8000-000000000001',url='/visualiser/experiment/'+experiment;
    const catalogue=fixture().catalogue;
    if(edition)catalogue.calculator_revision=edition.revision;
    const dom=new JSDOM(fs.readFileSync(path.join(build,'index.html'),'utf8'),{
      url:'https://localhost'+url,runScripts:'outside-only',pretendToBeVisual:true});
    try{
      Object.assign(dom.window,{TextEncoder,TextDecoder,URLSearchParams,scrollTo(){}});
      let allowOpening;
      const reads=[];
      const gate=new Promise(resolve=>{allowOpening=resolve;});
      dom.window.fetch=async(path,options)=>{
        reads.push(path);
        const api='/api/visualiser-experiments/'+experiment;
        if(path===api+'/catalogue?publication='+catalogue.publication){
          assert.equal(included,false);
          await gate;return Response.json(catalogue);
        }
        assert.equal(path,api+'?opening=1');
        assert.equal(options.headers?.Prefer,'include="catalogue"');
        if(included)await gate;
        const configurations=catalogue.configurations.map((c,i)=>({id:'00000000-0000-4000-8000-00000000000'+(i+2),
          configuration:c.id,name:c.name,charts:'ready',state:'succeeded',comparison:i?'ready':'not_applicable'}));
        return Response.json({format:'simpaths.visualiser.experiment.v1',experiment,url,configurations,
          ready:configurations.length,total:configurations.length,publication:catalogue.publication,pending:false,retryable:false,
          catalogue:included?catalogue:undefined});
      };
      const doc=dom.window.document;
      new vm.Script(fs.readFileSync(path.join(build,'visualiser.js'),'utf8')).runInContext(dom.getInternalVMContext());
      const expectedReads=included?1:2;
      await waitFor(()=>reads.length===expectedReads);
      assert.ok(doc.querySelector('main.vm-opening [role="status"]'));
      assert.equal(doc.querySelector('[role="tab"],.folder-structure-help,.vm-folder-help'),null);
      allowOpening();
      await waitFor(()=>doc.querySelector('a[href$="/archive"]')&&doc.body.textContent.includes('Policy A'));
      assert.equal(!!doc.querySelector('.vm-calculation-notice'),!!edition);
      assert.deepEqual([...doc.querySelector('.vm-source-actions').children].map(el=>el.textContent),
        ['Change configurations','Download comparison data','Open saved comparison','Visualise Locally Saved Data']);
      assert.equal(doc.querySelector('.vm-opening'),null);
      assert.equal(reads.length,expectedReads);
    }finally{dom.window.close();}
  });
}
for(const [edition,deleted] of [[null,0],...editions.flatMap(e=>[0,1,3].map(n=>[e,n]))]){
const historical=Boolean(edition);
test('the '+(edition?edition.revision.slice(0,8):'current')+' reader draws the prepared paired charts with '+deleted+' raw outputs deleted',async()=>{
  const errors=[],requests=[],key='a'.repeat(64);
  const console=new VirtualConsole();console.on('jsdomError',error=>errors.push(error.message));
  console.on('error',error=>errors.push(String(error)));
  const dom=new JSDOM(fs.readFileSync(path.join(build,'index.html'),'utf8'),{
    url:'http://localhost/visualiser/'+key,runScripts:'outside-only',pretendToBeVisual:true,virtualConsole:console,
  });
  try{
    const w=dom.window,doc=w.document;
    w.scrollTo=()=>{};
    w.ResizeObserver=class {constructor(cb){this.cb=cb;}observe(){this.cb([{contentRect:{width:900,height:500}}]);}disconnect(){}};
    w.SVGElement.prototype.getBBox=()=>({width:40,height:12,x:0,y:0});
    w.SVGElement.prototype.getComputedTextLength=()=>40;
    w.TextEncoder=TextEncoder;w.TextDecoder=TextDecoder;w.URLSearchParams=URLSearchParams;
    w.addEventListener('error',event=>errors.push(event.message));
    const configs=[{id:'base',role:'Baseline',name:'Reference'},{id:'a',role:'Scenario',name:'Policy A'},
      {id:'b',role:'Scenario',name:'Policy B <img src="canary">'}];
    let denied=false;
    const testBusyRead=deleted===0;
    let readerBusy=testBusyRead;
    const metadata={format:'simpaths.visualiser.catalogue.v1',publication:'b'.repeat(64),
      configurations:configs.map((c,i)=>({...c,key:i?'scenario_'+i:'baseline'})),seeds:['606','607','608'],
      comparison_available:true,notice:'Fictional paired results',limits:{response_bytes:8*1024**2,response_rows:20000},
      variables:[{name:row('baseline',40).variable,module:'Health',years:[2019],
        views:[{stratifier:'Overall',kind:'levels',bytes:2000,rows:3}]}]};
    if(historical)metadata.calculator_revision=edition.revision;
    let allowCatalogue;
    const catalogueGate=new Promise(resolve=>{allowCatalogue=resolve;});
    w.fetch=async function(url,options={}){
      requests.push(url);
      if(url.startsWith('/visualiser-assets/')){
        const pages={'interpreting-results.html':'Interpreting-results.html','citation.html':'citation.html','funders.html':'funders.html'};
        const file=pages[url.slice('/visualiser-assets/'.length)];
        assert.ok(file);return new Response(fs.readFileSync(path.join(build,file),'utf8'));
      }
      if(this?.document!==doc)throw new TypeError("Failed to execute 'fetch' on 'Window': Illegal invocation");
      if(url==='/api/visualiser/'+key+'/catalogue')await catalogueGate;
      if(url==='/api/visualiser/'+key) return Response.json({recalculation:{available:deleted===0,deleted,state:'available',configurations:['base','a','b']}});
      if(url==='/api/session')return Response.json({signed_in:true,csrf:'test'});
      if(url.endsWith('/recalculate')){
        assert.equal(options.method,'POST');assert.equal(options.headers['X-CSRF-Token'],'test');
        assert.equal(options.body,'{}');return Response.json({state:'pending'});
      }
      assert.ok(url.startsWith('/api/visualiser/'+key+'/'));
      if(denied)return new Response(JSON.stringify({error:'Sign in with an approved email'}),{status:403});
      if(url.endsWith('/catalogue'))return new Response(JSON.stringify(metadata));
      if(readerBusy&&url.includes('/view?')){
        readerBusy=false;
        return Response.json({error:'Visualiser results are busy. Try again shortly.'},{status:400});
      }
      const params=new URL(url,'http://localhost').searchParams;
      const ids=params.getAll('configuration');
      return new Response(JSON.stringify({format:'simpaths.visualiser.view.v1',publication:metadata.publication,
        selection:{variable:params.get('variable'),stratifier:params.get('stratifier'),kind:params.get('kind'),configurations:ids},
        series:ids.map(id=>{const i=configs.findIndex(c=>c.id===id);return{configuration:id,rows:[row(i?'scenario':'baseline',40+5*i)]};})}));
    };
    new vm.Script(fs.readFileSync(path.join(build,'visualiser.js'),'utf8')).runInContext(dom.getInternalVMContext());
    await waitFor(()=>requests.includes('/api/visualiser/'+key+'/catalogue'));
    assert.ok(doc.querySelector('main.vm-opening [role="status"]'));
    assert.equal(doc.querySelector('[role="tab"],.folder-structure-help,.vm-folder-help'),null);
    allowCatalogue();
    await waitFor(()=>doc.body.textContent.includes('Policy B'));
    const button=text=>Array.from(doc.querySelectorAll('button')).find(b=>b.textContent.trim()===text);
    assert.equal(Boolean(doc.querySelector('.vm-calculation-notice')),historical);
    if(historical&&deleted){
      const message=deleted===3?'these summaries can no longer be recalculated':'deleted for some selected configurations';
      await waitFor(()=>doc.querySelector('.vm-calculation-notice')?.textContent.includes(message));
      assert.equal(button('Recalculate with the latest method'),undefined);
    }else if(historical){
      await waitFor(()=>button('Recalculate with the latest method'));
      button('Recalculate with the latest method').click();
      await waitFor(()=>doc.body.textContent.includes('Recalculation requested.'));
      assert.equal(requests.filter(url=>url.endsWith('/recalculate')).length,1);
    }
    const help=button('View folder structure'),guidance=help.closest('p');
    const tab=id=>doc.querySelector('[role="tab"][href="#/'+id+'"]');
    if(tab('interpreting-results')){
      assert.match(guidance.textContent,/Baseline.*Scenario.*View folder structure/);
      assert.match(guidance.parentElement.querySelector('h3').textContent.trim(),/^Connect data$/i);
    }else{
      assert.ok(guidance.textContent.includes('folders sit within.'));
      assert.ok(guidance.textContent.indexOf('runs from your model output.')<guidance.textContent.indexOf('View folder structure'));
      assert.ok(guidance.textContent.indexOf('View folder structure')<guidance.textContent.indexOf('Use "Visualise Locally Saved Data"'));
      assert.ok(guidance.parentElement.querySelector('h4').textContent.includes('Getting Started'));
    }
    assert.equal(doc.querySelectorAll('.folder-structure-help, .vm-folder-help').length,1);
    assert.equal(doc.querySelector('[role="tooltip"]'),null);
    help.parentElement.dispatchEvent(new w.MouseEvent('mouseover',{bubbles:true}));
    await waitFor(()=>doc.querySelector('[role="tooltip"]'));
    assert.ok(doc.querySelector('[role="tooltip"]').textContent.includes('Your Data Folder/\n├── Baseline/'));
    assert.ok(doc.querySelector('[role="tooltip"]').textContent.includes('└── Scenario/'));
    help.parentElement.dispatchEvent(new w.MouseEvent('mouseout',{bubbles:true}));
    await waitFor(()=>!doc.querySelector('[role="tooltip"]'));
    help.focus();await waitFor(()=>doc.querySelector('[role="tooltip"]'));
    help.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
    await waitFor(()=>!doc.querySelector('[role="tooltip"]'));
    assert.equal(help.getAttribute('aria-expanded'),'false');
    help.click();await waitFor(()=>doc.querySelector('[role="tooltip"]'));
    help.blur();await waitFor(()=>!doc.querySelector('[role="tooltip"]'));
    Array.from(doc.querySelectorAll('button')).find(b=>/^Health\s*▼$/.test(b.textContent.trim())).click();
    await waitFor(()=>button('Mental Component Summary (MCS)'));
    button('Mental Component Summary (MCS)').click();
    if(testBusyRead){
      await waitFor(()=>!readerBusy);
      assert.equal(button('Retry chart'),undefined);
      assert.equal(button('Retry connection'),undefined);
    }
    await waitFor(()=>doc.querySelectorAll('svg path[fill="none"][stroke-dasharray]:not([stroke-dasharray="none"])').length===2);
    assert.ok(doc.body.textContent.includes('Policy A'));
    assert.ok(tab('interpreting-results') || doc.querySelector('a[href="/visualiser-assets/Interpreting-results.html"]'));
    assert.equal(doc.querySelector('img[src="canary"]'),null);
    button('Δ Baseline → Scenario').click();
    await waitFor(()=>doc.body.textContent.includes('uncertainty intervals use paired run differences'));
    assert.equal(requests.filter(url=>url.includes('/view?')).length,testBusyRead?2:1);
    assert.ok(requests.every(url=>!url.endsWith('/data')));
    if(tab('interpreting-results')){
      tab('interpreting-results').click();
      const panel=page=>doc.querySelector('.sp-page[data-page="'+page+'.html"] .container');
      await waitFor(()=>panel('interpreting-results'));
      panel('interpreting-results').querySelector('a[href="citation.html"]').click();
      await waitFor(()=>panel('citation'));
      tab('funders').click();
      await waitFor(()=>panel('funders')?.querySelector('img[src$="UKRILogo.png"]'));
      assert.equal(tab('funders').getAttribute('aria-selected'),'true');
      const home=Array.from(doc.querySelectorAll('[role="tab"]')).find(link=>link.textContent.trim()==='Visualiser');
      home.click();await waitFor(()=>button('Reload charts from server'));
    }
    denied=true;
    button('Reload charts from server').click();
    await waitFor(()=>doc.querySelector('.vm-source-message')?.textContent.includes('Sign in with an approved email'));
    assert.equal(doc.querySelectorAll('svg path[stroke-dasharray]').length,0);
    assert.equal(requests.at(-1),'/api/visualiser/'+key+'/catalogue');
    assert.deepEqual(errors,[]);
  }catch(error){
    error.message+='; fictional fixture state: '+JSON.stringify({errors,requests,
      sourceMessages:Array.from(dom.window.document.querySelectorAll('.vm-source-message')).map(p=>p.textContent),
      paths:dom.window.document.querySelectorAll('svg path[fill="none"][stroke-dasharray]:not([stroke-dasharray="none"])').length,
      buttons:Array.from(dom.window.document.querySelectorAll('button')).map(b=>b.textContent.trim())});
    throw error;
  }finally{dom.window.close();}
});
}
