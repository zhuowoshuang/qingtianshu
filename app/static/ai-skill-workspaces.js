(function(){
  'use strict';

  var $=function(selector,root){return (root||document).querySelector(selector)};
  var laoLiState={conversationId:null,runId:null,pollTimer:null,busy:false};
  var fiveDimensionState={runId:null,pollTimer:null,busy:false};
  var dimensionMeta=[
    {key:'fundamental',name:'基本面',focus:'经营质量、财务质量与盈利持续性'},
    {key:'industry',name:'行业面',focus:'产业周期、竞争格局与公司位置'},
    {key:'valuation',name:'估值面',focus:'估值口径、预期差与敏感性'},
    {key:'technical',name:'技术面',focus:'趋势结构、量价状态与关键位置'},
    {key:'risk',name:'风险面',focus:'反方证据、压力情景与失效条件'}
  ];

  function idempotencyKey(prefix){
    if(window.crypto&&window.crypto.randomUUID)return prefix+'-'+window.crypto.randomUUID();
    return prefix+'-'+Date.now()+'-'+Math.random().toString(36).slice(2);
  }

  function researchRequest(path,options){
    var opts=Object.assign({credentials:'same-origin'},options||{});
    opts.headers=Object.assign({'Accept':'application/json'},opts.headers||{});
    if(opts.body&&!opts.headers['Content-Type'])opts.headers['Content-Type']='application/json';
    return fetch(path,opts).then(function(response){
      return response.json().catch(function(){return {}}).then(function(body){
        if(!response.ok)throw new Error(body.detail||('请求失败：'+response.status));
        return body;
      });
    });
  }

  function notify(message){
    var node=$('#toast');
    if(!node)return;
    node.textContent=message;
    node.classList.add('show');
    window.setTimeout(function(){node.classList.remove('show')},2200);
  }

  function normalizeTarget(value){
    var raw=String(value||'').trim();
    var match=raw.match(/(?:^|\s)(\d{6})(?:\.(SS|SH|SZ|BJ))?(?:\s|$)/i);
    if(!match)throw new Error('请输入股票名称和 6 位 A 股代码');
    var code=match[1],suffix=(match[2]||'').toUpperCase();
    if(suffix==='SH')suffix='SS';
    if(!suffix)suffix=code.charAt(0)==='6'?'SS':(code.charAt(0)==='8'||code.charAt(0)==='4'?'BJ':'SZ');
    var symbol=code+'.'+suffix;
    var name=raw.replace(match[0], ' ').replace(/\s+/g,' ').trim();
    return {symbol:symbol,name:name||symbol};
  }

  function stopPolling(state){
    if(state.pollTimer)window.clearTimeout(state.pollTimer);
    state.pollTimer=null;
  }

  function elapsedLabel(run){
    var start=Date.parse(run.created_at||'');
    var end=Date.parse(run.finished_at||run.updated_at||'');
    if(!Number.isFinite(start)||!Number.isFinite(end)||end<start)return '';
    return '用时 '+Math.max(1,Math.round((end-start)/1000))+' 秒';
  }

  function plainParagraphs(text){
    var container=document.createDocumentFragment();
    var parts=String(text||'').replace(/\r/g,'').split(/\n{2,}/).map(function(item){return item.trim()}).filter(Boolean);
    if(!parts.length)parts=[String(text||'').trim()];
    parts.forEach(function(part){
      var p=document.createElement('p');
      p.textContent=part;
      container.appendChild(p);
    });
    return container;
  }

  function setLaoLiBusy(busy){
    laoLiState.busy=busy;
    var button=$('#startLaoLiDiagnosis');
    var send=$('#laoLiSend');
    if(button){button.disabled=busy;button.textContent=busy?'诊股进行中…':'开始诊股'}
    if(send)send.disabled=busy;
  }

  function renderLaoLi(run){
    var status=$('#laoLiStatus'),meta=$('#laoLiEvidenceMeta'),answer=$('#laoLiAnswer');
    if(!status||!answer)return;
    laoLiState.runId=run.run_id||laoLiState.runId;
    laoLiState.conversationId=run.conversation_id||laoLiState.conversationId;
    var state=String(run.status||'queued');
    if(state==='completed'){
      status.textContent='诊股完成';
      meta.textContent=elapsedLabel(run)||'证据快照已完成';
      answer.replaceChildren(plainParagraphs(run.main_answer||run.detailed_answer||'本次任务没有生成可展示的回答，请重试。'));
      setLaoLiBusy(false);
      stopPolling(laoLiState);
      return;
    }
    if(state==='failed'||state==='cancelled'){
      status.textContent=state==='cancelled'?'诊股已取消':'诊股失败';
      meta.textContent=elapsedLabel(run);
      answer.replaceChildren(plainParagraphs(run.error||'本次诊股没有完成，请重试。'));
      setLaoLiBusy(false);
      stopPolling(laoLiState);
      return;
    }
    status.textContent=state==='running'?'正在按老李框架诊股':'任务已入队';
    meta.textContent=run.snapshot_captured_at?'证据截止 '+run.snapshot_captured_at:'正在建立证据快照';
    answer.replaceChildren(plainParagraphs(state==='running'?'正在核对业绩、估值、产业信号和反方证据…':'任务已接收，等待研究进程处理…'));
    setLaoLiBusy(true);
    schedulePoll(laoLiState,renderLaoLi);
  }

  function readableValue(value,depth){
    if(value===null||value===undefined||value==='')return '';
    if(typeof value==='string'||typeof value==='number'||typeof value==='boolean')return String(value);
    if(Array.isArray(value))return value.map(function(item){return readableValue(item,(depth||0)+1)}).filter(Boolean).join('；');
    if(typeof value==='object'){
      return Object.keys(value).map(function(key){
        var text=readableValue(value[key],(depth||0)+1);
        return text?text:'';
      }).filter(Boolean).join('；');
    }
    return '';
  }

  function appendResearchSection(body,title,value,className){
    var text=readableValue(value,0);
    if(!text)return;
    var section=document.createElement('section');
    section.className='skill-research-block'+(className?' '+className:'');
    var heading=document.createElement('h4');
    heading.textContent=title;
    var paragraph=document.createElement('p');
    paragraph.textContent=text;
    section.append(heading,paragraph);
    body.appendChild(section);
  }

  function renderDimensionCard(meta,entry,index){
    var state=String((entry&&entry.status)||'queued');
    var article=document.createElement('article');
    article.className='five-dimension-card is-'+state+(state==='completed'?' is-open':'');
    article.dataset.dimension=meta.key;
    var head=document.createElement('div');
    head.className='five-dimension-head';
    var badge=document.createElement('span');
    badge.className='five-dimension-index';
    badge.textContent=String(index+1).padStart(2,'0');
    var copy=document.createElement('div');
    var title=document.createElement('h3');
    title.textContent=meta.name;
    var focus=document.createElement('p');
    focus.textContent=meta.focus;
    copy.append(title,focus);
    var stateNode=document.createElement('span');
    stateNode.className='five-dimension-state';
    stateNode.textContent={queued:'等待',running:'分析中',completed:'已完成',failed:'失败'}[state]||'等待';
    head.append(badge,copy,stateNode);
    var body=document.createElement('div');
    body.className='five-dimension-body';
    if(state==='completed'&&entry.result&&typeof entry.result==='object'){
      appendResearchSection(body,'核心判断',entry.result.research_thesis);
      appendResearchSection(body,'分析依据',entry.result.blocks);
      appendResearchSection(body,'结论',entry.result.conclusion);
      appendResearchSection(body,'数据与方法边界',entry.result.limitations,'skill-research-limitations');
      appendResearchSection(body,'来源',entry.result.sources);
    }else if(state==='failed'){
      var error=document.createElement('p');
      error.textContent='该维度返回格式未通过校验，请重试本次分析。';
      body.appendChild(error);
      article.classList.add('is-open');
    }else{
      var pending=document.createElement('p');
      pending.textContent=state==='running'?'正在生成结构化研究结果…':'等待任务开始…';
      body.appendChild(pending);
    }
    head.addEventListener('click',function(){article.classList.toggle('is-open')});
    article.append(head,body);
    return article;
  }

  function setFiveBusy(busy){
    fiveDimensionState.busy=busy;
    var button=$('#startFiveDimension');
    if(button){button.disabled=busy;button.textContent=busy?'五维分析中…':'开始五维分析'}
  }

  function renderFiveDimension(run){
    var status=$('#fiveDimensionStatus'),metaNode=$('#fiveDimensionEvidenceMeta'),list=$('#fiveDimensionList');
    if(!status||!list)return;
    fiveDimensionState.runId=run.run_id||fiveDimensionState.runId;
    var dimensions=run.dimensions||{};
    list.replaceChildren();
    dimensionMeta.forEach(function(meta,index){list.appendChild(renderDimensionCard(meta,dimensions[meta.key],index))});
    var state=String(run.status||'queued');
    if(state==='completed'||state==='constrained'){
      status.textContent=state==='completed'?'五维分析完成':'五维分析部分完成';
      metaNode.textContent=elapsedLabel(run)||'五个维度共用同一证据快照';
      setFiveBusy(false);
      stopPolling(fiveDimensionState);
      return;
    }
    if(state==='failed'||state==='cancelled'){
      status.textContent=state==='cancelled'?'分析已取消':'五维分析失败';
      metaNode.textContent=elapsedLabel(run);
      setFiveBusy(false);
      stopPolling(fiveDimensionState);
      return;
    }
    status.textContent=state==='running'?'五个维度并行分析中':'任务已入队';
    metaNode.textContent=run.snapshot_captured_at?'证据截止 '+run.snapshot_captured_at:'正在建立统一证据快照';
    setFiveBusy(true);
    schedulePoll(fiveDimensionState,renderFiveDimension);
  }

  function schedulePoll(state,renderer){
    stopPolling(state);
    if(!state.runId)return;
    state.pollTimer=window.setTimeout(function(){
      researchRequest('/me/ai-research/runs/'+encodeURIComponent(state.runId))
        .then(renderer)
        .catch(function(error){
          stopPolling(state);
          state.busy=false;
          notify(error.message);
        });
    },1600);
  }

  function runLaoLiDiagnosis(){
    if(laoLiState.busy)return;
    var target,question=String($('#laoLiQuestion').value||'').trim();
    try{target=normalizeTarget($('#laoLiTarget').value)}catch(error){notify(error.message);return}
    if(!question){notify('请先填写诊股问题');return}
    setLaoLiBusy(true);
    $('#laoLiStatus').textContent='正在提交';
    researchRequest('/me/ai-research/runs',{
      method:'POST',
      headers:{'Idempotency-Key':idempotencyKey('laoli')},
      body:JSON.stringify({question:question,targets:[target],conversation_id:laoLiState.conversationId})
    }).then(renderLaoLi).catch(function(error){
      setLaoLiBusy(false);
      $('#laoLiStatus').textContent='提交失败';
      notify(error.message);
    });
  }

  function runFiveDimensionAnalysis(){
    if(fiveDimensionState.busy)return;
    var target;
    try{target=normalizeTarget($('#fiveDimTarget').value)}catch(error){notify(error.message);return}
    setFiveBusy(true);
    $('#fiveDimensionStatus').textContent='正在提交';
    researchRequest('/me/ai-research/five-dimension-runs',{
      method:'POST',
      headers:{'Idempotency-Key':idempotencyKey('five-dimension')},
      body:JSON.stringify({symbol:target.symbol,name:target.name,focus:String($('#fiveDimFocus').value||'').trim()})
    }).then(renderFiveDimension).catch(function(error){
      setFiveBusy(false);
      $('#fiveDimensionStatus').textContent='提交失败';
      notify(error.message);
    });
  }

  function restoreCurrent(){
    researchRequest('/me/ai-research/runs/current').then(function(body){
      if(body.item)renderLaoLi(body.item);
    }).catch(function(){});
    researchRequest('/me/ai-research/five-dimension-runs/current').then(function(body){
      if(body.item)renderFiveDimension(body.item);
    }).catch(function(){});
  }

  function init(){
    if(!$('#lao-li-workspace')||!$('#five-dimension-workspace'))return;
    $('#startLaoLiDiagnosis').addEventListener('click',runLaoLiDiagnosis);
    $('#startFiveDimension').addEventListener('click',runFiveDimensionAnalysis);
    $('#laoLiSend').addEventListener('click',function(){
      var followup=$('#laoLiFollowup');
      if(!String(followup.value||'').trim())return;
      $('#laoLiQuestion').value=String(followup.value||'').trim();
      followup.value='';
      runLaoLiDiagnosis();
    });
    $('#laoLiFollowup').addEventListener('keydown',function(event){
      if(event.key==='Enter'&&!event.shiftKey){event.preventDefault();$('#laoLiSend').click()}
    });
    $('#lao-li-workspace').querySelectorAll('.chip').forEach(function(chip){
      chip.addEventListener('click',function(){
        if(chip.id==='analystExpectationsAction')return;
        $('#laoLiQuestion').value=chip.textContent.trim();
      });
    });
    dimensionMeta.forEach(function(meta,index){
      $('#fiveDimensionList').appendChild(renderDimensionCard(meta,{status:'queued'},index));
    });
    restoreCurrent();
  }

  window.__qingshuSkillWorkspaces={
    runLaoLiDiagnosis:runLaoLiDiagnosis,
    runFiveDimensionAnalysis:runFiveDimensionAnalysis
  };
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);
  else init();
})();
