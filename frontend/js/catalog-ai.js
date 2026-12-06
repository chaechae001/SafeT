/* AI 근거·질문 표시. 모델 문장은 text()로만 표시하고 등급은 서버 응답을 사용한다. */
(function($,S){
  'use strict';
  var drafts={};
  // shortcut: 검토 후보에는 scenario_id만 와서 카탈로그 1.1의 작업·사고 유형을 복사해 둠. 카탈로그가 바뀌면 API가 이름을 주도록 바꿀 것.
  var SCENARIO_NAMES={"ENV": "통로 이동 · 넘어짐", "LADDER": "고소 청소·물건 인출 · 추락", "TRANS": "운반대차·고온물 운반 · 끼임", "STORAGE": "식자재 적재·인출 · 낙하 타격", "COLD": "냉동실 내부 작업 · 갇힘", "KNIFE": "칼을 이용한 식재료 절단 · 베임", "UV": "자외선 소독기 사용 · 눈", "CUT": "채소·육류 가공 · 절단", "MIX": "혼합·반죽·제면 · 말림", "RICE": "취반·보온 작업 · 끼임", "GAS": "가스 연소기 사용 · 화재", "KETTLE": "회전 국솥 취급 · 화상", "FRY": "튀김 조리 · 고온유 화상", "GRIDDLE": "철판 조리 · 화상", "OVEN": "오븐 조리 · 화상", "VENT": "후드·환기설비 사용 및 청소 · 흡입 건강장해", "SERVE": "배식통 취급 · 손 끼임", "LIFT": "소형화물승강기 사용 · 끼임", "DELIVERY": "이륜차·차량 배달 · 교통 충돌", "WASH": "식기세척기 사용 · 끼임", "CHEM": "세정제 취급 · 화학 화상", "ELECT": "전기기기 주변 물청소 · 감전", "FIRE": "화기·기름 취급 · 화재", "MSD": "반복 작업·중량물 취급 · 근골격계 질환", "PSYCH": "고객 응대·업무 수행 · 정신/신체 건강장해", "KNIFE_STORAGE": "소형 칼 보관 · 경미한 베임"};
  function scenarioName(id){return SCENARIO_NAMES[id] || id;}
  function key(item,q){return item+':'+q;}
  function evidence(parent,it){
    if(it.authoring)return;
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
      var reviewBox = rag;
      if(!pendingOnly && (doc.review_candidates || []).length){
        reviewBox = $('<details class="review-disclosure">').appendTo(rag);
        $('<summary>').text('추가 작업 확인 ' + doc.review_candidates.length + '건').appendTo(reviewBox);
        $('<p class="hint">').text('등록한 기기나 비슷한 작업에서 찾았지만, 입력한 글에는 나오지 않은 작업이에요. 우리 가게에서 하지 않는 작업이면 체크해 주세요. 하는 작업이면 체크하지 말고 평가표에 위험을 추가해 주세요. 모두 정리해야 평가표를 확정할 수 있어요.').appendTo(reviewBox);
      }
      (doc.review_candidates || []).forEach(function(c){
        if(pendingOnly){
          $('<p>').text(scenarioName(c.scenario_id)+' · '+(c.reason==='input_denies_work'?'글에서 하지 않는다고 함':'글에 나오지 않음')).appendTo(rag);
          return;
        }
        var label=$('<label>').appendTo(reviewBox);
        $('<input type="checkbox" class="candidate-exclusion">').val(c.scenario_id).prop('checked',(doc.excluded_review_candidates || []).includes(c.scenario_id)).appendTo(label);
        label.append(document.createTextNode(' '+scenarioName(c.scenario_id)+' — 우리 가게에서 하지 않음'+(c.reason==='input_denies_work'?' (글에서 하지 않는다고 함)':'')));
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
