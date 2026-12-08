(function () {
  "use strict";
  const allDimensions = [
    {"id":"transport_convenience","name":"交通便利性","items":[["one_way_minutes","到景点的单程用时较短","单程省时"],["transfer_count","坐公交或地铁时换乘方便","换乘方便"],["walking_meters","去景点途中少走路","少走路"]]},
    {"id":"reservation_flexibility","name":"预约灵活度","items":[["reservation_flexibility","无需预约，临时决定出发也能入场","临时可入场"]]},
    {"id":"visit_autonomy","name":"游览路线自主度","items":[["visit_autonomy","游览路线可以自己选","自选路线"]]},
    {"id":"stay_flexibility","name":"停留时间自主度","items":[["stay_flexibility","景点停留时间的灵活程度","自由停留"]]},
    {"id":"spatial_openness","name":"视野开阔度","items":[["spatial_openness","景点的视野开阔程度","开阔视野"]]},
    {"id":"quietness","name":"环境安静度","items":[["quietness","环境的安静程度","安静环境"]]},
    {"id":"low_crowd_interference","name":"人群通行顺畅度","items":[["low_crowd_interference","出行时人群通行顺畅度","通行顺畅"]]},
    {"id":"trending_checkins","kind":"interest","name":"热门打卡偏好","items":[["trending_checkins","景点或路线为小红书等平台上的热门打卡地","热门打卡"]]}
  ];
  const dimensions = allDimensions.filter(dim => dim.id !== "visit_autonomy");
  const choices = [
    {"id":"any","label":"完全不在意","score":1},
    {"id":"low","label":"不太在意","score":2},
    {"id":"nice","label":"有些在意","score":3},
    {"id":"care","label":"比较在意","score":4},
    {"id":"first","label":"非常在意","score":5}
  ];
  const portraits = [
    {"id":"transport_convenience","name":"出行省时派","alt":"手持交通卡的旅人","tile":0},
    {"id":"reservation_flexibility","name":"即兴出发家","alt":"拎着挎包走出敞开大门的旅人","tile":1},
    {"id":"visit_autonomy","name":"路线主理人","alt":"摊开地图挑选路线的旅人","tile":2},
    {"id":"stay_flexibility","name":"慢游留步客","alt":"坐在长椅上画速写的旅人","tile":3},
    {"id":"spatial_openness","name":"远景收集员","alt":"在江边举起望远镜的旅人","tile":4},
    {"id":"quietness","name":"树荫寻静客","alt":"倚在树荫下安静读书的旅人","tile":5},
    {"id":"low_crowd_interference","name":"自在漫步者","alt":"背着轻便行囊自在行走的旅人","tile":6},
    {"id":"trending_checkins","name":"城市打卡客","alt":"摊开地图寻找热门打卡点的旅人","tile":2},
    {"id":"mixed","name":"多面体验派","alt":"拿着多张旅行明信片的旅人","tile":7},
    {"id":"neutral","name":"随缘旅行者","alt":"抱着一本空白旅行手记的旅人","tile":8}
  ];
  function leadingDimensions(responses, evidence = {}) {
    const ranks = dimensions.map(dim => {
      const scores = dim.items.map(([key]) => choices.find(c => c.id === responses[key] || c.score === responses[key])?.score ?? 0);
      const peak = Math.max(...scores);
      const mentioned = dim.items.some(([key], i) => scores[i] === peak && !evidence[key]?.kind && evidence[key]?.score === peak);
      const breadth = scores.reduce((sum, value) => sum + value, 0) / scores.length;
      return {dim, rank: peak + (mentioned ? 0.35 : 0) + breadth * 0.04};
    });
    const top = Math.max(...ranks.map(item => item.rank));
    return ranks.filter(item => Math.abs(item.rank - top) < 0.0001).map(item => item.dim);
  }
  function buildProfile(responses, tripContext = {}, version = "questionnaire_v6", evidence = {}, priority = "") {
    const answers = {}, dimensionScores = {}, preferences = [], tags = [], interestTags = [];
    const legacy = responses.visit_autonomy != null;
    const separateInterest = legacy || version === "questionnaire_v5";
    const activeDimensions = legacy ? allDimensions : dimensions;
    for (const dim of activeDimensions) {
      if (legacy && dim.kind === "interest" && responses[dim.id] == null) {
        dimensionScores[dim.id] = null;
        continue;
      }
      const known = [];
      for (const [key, question, tag] of dim.items) {
        const value = responses[key];
        const answer = choices.find(c => c.id === value || c.score === value);
        if (!answer) throw new Error("请完成此题："+question);
        answers[key] = answer.score;
        known.push(answer.score);
        if (separateInterest && dim.kind === "interest") {
          if (answer.score >= 4) interestTags.push(tag);
          continue;
        }
        const isRoute = dim.id === "transport_convenience";
        preferences.push({dimension_id:dim.id, metric:isRoute ? key : null,
          direction:answer.score===1 ? "indifferent" : isRoute ? "lower" : "higher",
          priority:answer.score===1 ? null : answer.score, state:"confirmed", evidence:question+" → "+answer.label, item_id:key});
        tags.push({tag,score:answer.score});
      }
      dimensionScores[dim.id] = Math.max(...known);
    }
    const experience = separateInterest ? activeDimensions.filter(dim => dim.kind !== "interest") : activeDimensions;
    const peak = Math.max(...experience.map(dim => dimensionScores[dim.id]));
    const highlights = peak >= 3 ? tags.filter(t=>t.score===peak).map(t=>t.tag) : [];
    const leaders = separateInterest ? experience.filter(d=>dimensionScores[d.id]===peak) : leadingDimensions(responses, evidence);
    const avatarId = peak <= 2 ? "neutral" : leaders.length===1 ? leaders[0].id : leaders.some(d => d.id === priority) ? priority : "mixed";
    const strength = choices.find(c=>c.score===peak).label;
    const summary = highlights.length ? "这次出游，你对“"+highlights.join("、")+"”选了“"+strength+"”。" :
      "这次出游，你对问卷里的这些方面都比较随意。";
    const constraints = tripContext.total_minutes == null ? [] : [{field:"total_minutes",operator:"<=",
      value:tripContext.total_minutes,unit:"min",evidence:"整趟出行最多 "+tripContext.total_minutes+" 分钟"}];
    const missing = Object.keys(dimensionScores).filter(id => dimensionScores[id] == null);
    return {source:legacy ? (missing.length ? "questionnaire_v3" : "questionnaire_v4") : version,answers,dimension_scores:dimensionScores,confirmed_preferences:preferences,
      interest_tags:interestTags,unconfirmed_dimensions:missing,unanswered_items:[...missing],trip_context:tripContext,constraints,
      highlights,summary,avatar_id:avatarId,priority};
  }
  const api={dimensions,choices,portraits,buildProfile,leadingDimensions};
  if (typeof module !== "undefined" && module.exports) module.exports=api;
  if (typeof window !== "undefined") window.ShanghaiSurvey=api;
})();
