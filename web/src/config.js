// 배포할 때 build.mjs가 환경변수로 채운다. 키·주소를 이 파일에 직접 적지 않는다.
window.DC_CONFIG = {
  // 제보용 구글 폼 '미리 채운 링크' (REPORT_URL). {name}·{id}·{gu}·{kind}(무엇이 틀렸나)·{memo}(자세히) 를 넣어 두면
  // 그 값으로 바뀐다. 예: https://docs.google.com/forms/d/e/…/viewform?usp=pp_url&entry.1={name}&entry.2={kind}&entry.3={memo}
  // 비어 있으면 제보 화면은 열리지만 보내기 버튼이 '준비 중'으로 잠긴다.
  REPORT_URL: "__REPORT_URL__",
  // 브이월드 배경지도 키 (VWORLD_KEY). 브라우저에 보이는 키라 브이월드에서 도메인 제한을 꼭 건다. 비어 있으면 OpenStreetMap.
  VWORLD_KEY: "__VWORLD_KEY__",
  DATA_URL: "data/all.json",
  // 자리·접수 알림 Worker (live/). 비우면 알림과 지금 상태가 화면에서 사라진다.
  LIVE_URL: "https://dongne-court-live.hwarang-app.workers.dev",
  BUILT: "__BUILT__",
};
