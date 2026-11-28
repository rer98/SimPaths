/* (C) Copyright 2026, by Ross Richardson
 * Follow a stable, authorised experiment while immutable chart parts become ready.
 * Status refreshes never request preparation or recalculate scientific results.
 * @author ross richardson
 */
import {SectionSource,boundedJSON,busyRead,validateCatalogue} from './section_source.mjs';
import {selectionQuery,validateSelection} from './experiment_choices.mjs';
const uuid=value=>typeof value==='string'&&/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(value);
const hash=value=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value);
const text=value=>typeof value==='string'&&value.length>0&&value.length<=200&&!/[\u0000-\u001f]/.test(value);

export function validateExperiment(value,experiment){
  if(!value||value.format!=='simpaths.visualiser.experiment.v1'||value.experiment!==experiment||
      value.url!=='/visualiser/experiment/'+experiment||!Number.isInteger(value.ready)||
      !Number.isInteger(value.total)||value.ready<0||value.ready>value.total||value.total>9||
      !(value.publication===null||hash(value.publication))||typeof value.pending!=='boolean'||
      typeof value.retryable!=='boolean'||!Array.isArray(value.configurations)||value.configurations.length!==value.total)
    throw Error('Experiment chart status is unavailable.');
  const ids=new Set();
  for(const config of value.configurations){
    if(!uuid(config.id)||ids.has(config.id)||!text(config.configuration)||!text(config.name)||
        !text(config.state)||!text(config.charts)||!text(config.comparison))throw Error('Experiment chart status is unavailable.');
    ids.add(config.id);
  }
  if(value.ready!==value.configurations.filter(c=>c.charts==='ready').length||!!value.ready!==!!value.publication)
    throw Error('Experiment chart status is inconsistent.');
  return value;
}

export function preparationLabel(row,comparison=false,requested=false){
  const state=comparison?row.comparison:row.charts;
  const title=comparison?'Comparison':'Charts';
  if(state==='not_applicable')return '';
  if(state==='ready')return title+' ready';
  if(state==='incompatible')return title+' unavailable · retained summaries require a different Visualiser calculation version';
  if(state==='failed')return title+' preparation failed';
  if(['expired','evicted'].includes(state))return title+' '+state;
  if(['review','cancelled','expired','blocked'].includes(row.state))return title+' unavailable';
  if(['queued','waiting','active'].includes(row.state))return title+' waiting for simulation';
  if(state==='waiting_baseline')return 'Comparison waiting for baseline';
  if(state==='processing'){
    const counts=comparison?row.comparison_progress:row.chart_progress;
    const detail=counts&&counts.total>0?' ('+counts.processed+'/'+counts.total+' repetitions processed)':'';
    return (comparison?'Preparing comparison':'Preparing charts')+detail;
  }
  if(state==='queued'&&!requested&&row[comparison?'comparison_pending':'charts_pending']===false)
    return title+' not yet prepared';
  if(state==='queued'||requested&&row.selectable!==false)return title+' queued';
  if(state==='unavailable'&&row.selectable)return title+' not yet prepared';
  return title+' unavailable';
}

export class ExperimentSource extends SectionSource{
  constructor(experiment,{onUpdated=()=>{},onStatus=()=>{},onChooseRequired,selection=null,...options}={}){
    if(!uuid(experiment))throw Error('Invalid experiment.');
    super(experiment.replaceAll('-','').repeat(2),options);
    this.experiment=experiment;this.url='/api/visualiser-experiments/'+experiment;
    this.selection=selection===null?null:validateSelection(selection);
    this.archiveURL=this.url+'/archive';
    if(this.selection){
      const query=selectionQuery(this.selection),fetcher=this.fetcher,prefix=this.url;
      this.archiveURL+='?'+query;
      // All status, catalogue and section reads carry the same immutable view.
      this.fetcher=(url,init)=>{
        const parsed=new URL(url,'https://visualiser.invalid');
        if(parsed.pathname===prefix||parsed.pathname.startsWith(prefix+'/')){
          for(const [key,value] of query)parsed.searchParams.append(key,value);
          url=parsed.pathname+'?'+parsed.searchParams;
        }
        return fetcher(url,init);
      };
    }
    this.onChooseRequired=onChooseRequired;
    this.pinPublication=true;this.status=null;this.onUpdated=onUpdated;this.onStatus=onStatus;
    this.refreshing=null;
  }
  refresh(signal,{background=false}={}){
    return this.whileBusy(()=>this.sharedRefresh(signal),signal,background);
  }
  async sharedRefresh(signal){
    if(this.closed||signal?.aborted)throw new DOMException('Chart source closed.','AbortError');
    if(!this.refreshing){
      // A cancelled chart must not cancel another chart or the page's status
      // refresh. The shared read belongs to this source, not its first caller.
      const controller=new AbortController();this.refreshAbort=controller;
      const promise=this.refreshOnce(controller.signal).finally(()=>{
        if(this.refreshing===promise){this.refreshing=null;this.refreshAbort=null;}
      });this.refreshing=promise;
    }
    if(!signal)return this.refreshing;
    const promise=this.refreshing;
    return new Promise((resolve,reject)=>{
      const cancelled=()=>reject(new DOMException('Chart request cancelled.','AbortError'));
      signal.addEventListener('abort',cancelled,{once:true});
      const finish=(callback,value)=>{signal.removeEventListener('abort',cancelled);callback(value);};
      promise.then(value=>finish(resolve,value),error=>finish(reject,error));
    });
  }
  close(){this.refreshAbort?.abort();super.close();}
  async refreshOnce(signal,retry=true){
    try{
      const automatic=!this.selection&&!!this.onChooseRequired;
      const wantCatalogue=!this.catalogue;
      const response=await this.fetcher(automatic?this.url+'?opening=1':this.url,{credentials:'same-origin',cache:'no-store',signal,
        headers:wantCatalogue?{Prefer:'include="catalogue"'}:undefined});
      const {value,bytes}=await boundedJSON(response,(wantCatalogue?768:256)*1024,signal);
      this.stats.bytes+=bytes;
      if(this.closed||signal?.aborted)throw new DOMException('Chart source closed.','AbortError');
      const scope=response.headers?.get('x-visualiser-cache-scope');
      if(this.scope&&scope!==this.scope){
        await this.clear();this.invalidate();throw Error('Your sign-in has changed. Return to Results and reopen the Visualiser.');
      }
      if(automatic&&value?.format==='simpaths.visualiser.choose.v1'&&value.experiment===this.experiment){
        this.onChooseRequired();return null;
      }
      const {catalogue:included,...status}=validateExperiment(value,this.experiment);
      this.scope=hash(scope)?scope:null;
      this.diskActive=!!(this.scope&&this.disk&&await this.disk.activate(this.scope));
      const previous=this.status;this.status=status;this.onStatus(status,previous);
      if(!status.publication){
        if(this.catalogue){await this.clear();this.catalogue=null;this.onUpdated(null);}
        return null;
      }
      if(this.catalogue?.publication===status.publication)return this.catalogue;
      let metadata=included;
      if(metadata===undefined){
        // Older hosts and refreshes with a changed publication use the separate catalogue.
        const result=await this.fetcher(this.url+'/catalogue?publication='+status.publication,
          {credentials:'same-origin',cache:'no-store',signal});
        const parsed=await boundedJSON(result,512*1024,signal);
        this.stats.bytes+=parsed.bytes;metadata=parsed.value;
      }
      const catalogue=validateCatalogue(metadata);
      if(catalogue.publication!==status.publication)throw Error('Experiment chart metadata changed.');
      if(this.closed||signal?.aborted)throw new DOMException('Chart source closed.','AbortError');
      if(this.catalogue)await this.clear();
      this.catalogue=catalogue;this.stats.catalogueRequests++;
      this.onUpdated(catalogue);return catalogue;
    }catch(error){
      if(error.status===409&&retry&&!busyRead(error))return this.refreshOnce(signal,false);
      if([401,403,404].includes(error.status))this.invalidate();
      throw error;
    }
  }
  async metadata(signal,options){
    const catalogue=await this.refresh(signal,options);
    if(!catalogue)throw Error('Charts will appear here as configuration preparation finishes.');
    return catalogue;
  }
  async load(selection,signal){
    const previous=this.catalogue?.publication;
    try{return await super.load(selection,signal);}
    catch(error){
      if(error.status!==409||busyRead(error))throw error;
      await this.refresh(signal);
      if(this.catalogue?.publication===previous)throw error;
      return super.load(selection,signal);
    }
  }
}
