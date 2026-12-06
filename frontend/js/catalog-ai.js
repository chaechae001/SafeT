/* AI 근거·질문 표시. 모델 문장은 text()로만 표시하고 등급은 서버 응답을 사용한다. */
(function($,S){
  'use strict';
  var drafts={};
  function key(item,q){return item+':'+q;}
  function evidence(parent,it){
    if(it.authoring){
      $('<h3>').text('입력에서 확인한 내용').appendTo(parent);
      it.authoring.row.evidence.forEach(function(e){$('<p>').text(e.statement).appendTo(parent);});
      var unknown=it.authoring.row.control_evidence.filter(function(e){return e.state==='unknown';}).length;
      $('<p class="hint">').text('현재 안전조치 '+unknown+'개 미확인 · 미실시로 단정하지 않습니다.').appendTo(parent);
      return;
    }
    var a=it.catalog && it.catalog.ai_analysis;if(!a)return;
    $('<h3>').text('AI가 찾은 위험 후보와 근거').appendTo(parent);
    $('<p>').text(a.rationale).appendTo(parent);
    a.evidence.forEach(function(e){$('<p class="hint">').text(e.media_id+' · '+e.statement).appendTo(parent);});
    $('<p class="hint">').text('모델: '+a.model+' · 사용자 확인 전 후보이며 등급은 공통 기준으로 계산합니다.').appendTo(parent);
    if(it.catalog.scenario.source_refs){
      $('<p class="hint">').text('기준 자료: '+it.catalog.scenario.source_refs.map(function(r){return r.document_id+' '+r.printed_page+'쪽';}).join(', ')).appendTo(parent);
    }
  }
  function summary(doc,submit){
    if(!$('#rag-status-panel').length)$('<section id="rag-status-panel" class="section" aria-live="polite">').insertBefore('#need-box');
    var rag=$('#rag-status-panel').empty().prop('hidden',doc.assessment_mode!=='input_based');
    if(doc.assessment_mode==='input_based'){
      $('<h2>').text('위험성평가표 작성 결과').appendTo(rag);
      var pendingOnly = !doc.items.length && ((doc.review_candidates || []).length || (doc.unmatched_risks || []).length);
      if(pendingOnly) $('<p>').text('작업 근거가 확인된 평가 항목이 없어 검토 후보만 초안으로 보관합니다.').appendTo(rag);
      if(!pendingOnly && (doc.review_candidates || []).length){
        $('<p class="hint">').text('현장에서 하지 않는 작업만 제외해 주세요. 실제 작업이거나 작업 여부가 미확인인 후보는 평가를 마칠 때까지 확정을 보류합니다.').appendTo(rag);
      }
      (doc.review_candidates || []).forEach(function(c){
        if(pendingOnly){
          $('<p>').text(c.scenario_id+' · '+(c.reason==='input_denies_work'?'입력에서 작업 미사용':'작업 미확인')).appendTo(rag);
          return;
        }
        var label=$('<label>').appendTo(rag);
        $('<input type="checkbox" class="candidate-exclusion">').val(c.scenario_id).prop('checked',(doc.excluded_review_candidates || []).includes(c.scenario_id)).appendTo(label);
        label.append(document.createTextNode(' '+c.scenario_id+' · '+(c.reason==='input_denies_work'?'입력에서 작업 미사용':'작업 미확인')+' · 현장 비적용으로 제외'));
      });
      if((doc.unmatched_risks || []).length){
        $('<p class="hint">').text('다음 위험은 기준 연결을 확인해야 합니다.').appendTo(rag);
        (doc.unmatched_risks || []).forEach(function(x){$('<p class="hint">').text(x.replace('RAG 시나리오 매핑 없음: EQ_FRYER:gas','튀김기 가스 위험: 기준 연결 미확인').replace('RAG 시나리오 매핑 없음: EQ_FRYER:respiratory','튀김기 호흡기 위험: 기준 연결 미확인')).appendTo(rag);});
      }
    }
    if(!$('#ai-question-panel').length)$('<section id="ai-question-panel" class="section" aria-live="polite">').insertBefore('#need-box');
    var parent=$('#ai-question-panel').empty(),questions=[];
    doc.items.forEach(function(it){var a=it.catalog && it.catalog.ai_analysis;if(a)a.questions.forEach(function(q){questions.push({item:it.id,q:q});});});
    parent.prop('hidden',!questions.length);if(!questions.length)return;
    $('<h2>').text('추가 확인이 필요해요').appendTo(parent);
    $('<p class="hint">').text('질문에 답한 뒤 현재 조치를 확인해 주세요. 답변 분석 전에는 위험도를 확정하지 않습니다.').appendTo(parent);
    questions.forEach(function(entry,i){
      var q=entry.q,k=key(entry.item,q.id),id='ai-answer-'+i;
      $('<label class="label">').attr('for',id).text(q.text).appendTo(parent);
      $('<textarea class="textarea" maxlength="2000">').attr('id',id).val(drafts[k] || '').on('input',function(){drafts[k]=this.value;}).appendTo(parent);
    });
    $('<button class="btn" type="button">').text('답변 반영').on('click',function(){
      var answers=questions.filter(function(e){return (drafts[key(e.item,e.q.id)] || '').trim();}).map(function(e){return {item_id:e.item,question_id:e.q.id,answer:drafts[key(e.item,e.q.id)].trim()};});
      if(!answers.length){S.toast('답변을 입력해 주세요.');return;}submit(answers);
    }).appendTo(parent);
  }
  function lawOf(it) {
    var selected = it.selected_law;
    if (selected && it.manual_law) return {name:selected.law_name, locator:selected.locator, title:selected.article_title,
      quote:selected.quote, from:selected.effective_from, status:'작성자가 선택한 법령'};
    if ((it.manual_law || '').trim()) return {name:it.manual_law.trim(), status:'작성자 직접 입력', manual:true};
    var c = it.law_reference || (it.catalog && it.catalog.risk_law && it.catalog.risk_law.law);
    if ((!c || c.mapping_version !== 2) && it.law && it.law.name) return { name: it.law.name, locator: '', title: '', quote: it.law.summary || '', status: '' };
    if (c && c.candidate && c.candidate.law_name) return { name: c.candidate.law_name, locator: c.candidate.locator, title: c.candidate.article_title,
      quote: c.candidate.quote, from: c.candidate.effective_from, status: c.status || '자동 검색 후보 · 적용 여부는 작성자가 확인' };
    return null;
  }
  S.catalogAI={lawOf:lawOf,summary:summary,detail:function(it){var box=$('#ai-evidence').empty();evidence(box,it);box.prop('hidden',!box.children().length);},
    readonly:evidence,clear:function(){drafts={};},snapshot:function(){return drafts;},restore:function(x){drafts=x || {};},hasDraft:function(){return Object.keys(drafts).some(function(k){return !!drafts[k];});}};
})(jQuery,window.SafeT);
