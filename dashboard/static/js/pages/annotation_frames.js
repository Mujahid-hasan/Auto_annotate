// dashboard/static/js/pages/annotation_frames.js — the 30 gold frames, re-rooted at /Datasets.
(function () {
  "use strict";
  var SHARED = "telehandler_all_all_20261107_122637";
  var PERSON = "person_rawp23_all_20261113_210759";
  var rows = [
    ["20260907_010840__3391786.jpg", "shared", SHARED, "dump/api/p46_c37_2026-09-07_2026-09-09", 15224, 5583],
    ["20260205_235023__2082487.jpg", "shared", SHARED, "dump/grounded/clustered-data", 7571, 2619],
    ["20260223_031020__2157022.jpg", "shared", SHARED, "dump/grounded/clustered-data", 7571, 2619],
    ["2025-12-11T04-33-57Z_1642301.jpeg", "shared", SHARED, "dump/grounded/construction-site-detection", 7571, 2619],
    ["20260206_003354__2082748.jpg", "shared", SHARED, "inf/cv2", 7571, 2619],
    ["20260212_051300__2110305.jpg", "shared", SHARED, "inf/cv2", 7571, 2619],
    ["20260224_054725__2162277.jpg", "shared", SHARED, "inf/cv2", 7571, 2619],
    ["20260309_050322__2260015.jpg", "shared", SHARED, "inf/cv2", 7571, 2619],
    ["20260319_031855__2332916.jpg", "shared", SHARED, "inf/cv2", 7586, 2801],
    ["20260907_015342__3392320.jpg", "shared", SHARED, "inf/cv2", 15224, 5583],
    ["20260907_010940__3391798.jpg", "shared", SHARED, "dump/api/p46_c37_2026-09-07_2026-09-09", 15224, 5583],
    ["20260907_011040__3391810.jpg", "shared", SHARED, "dump/api/p46_c37_2026-09-07_2026-09-09", 15224, 5583],
    ["20260317_052129__2325020.jpg", "shared", SHARED, "inf/cv2", 7543, 2612],
    ["20260907_013741__3392131.jpg", "shared", SHARED, "inf/cv2", 15224, 5583],
    ["20260907_011641__3391882.jpg", "shared", SHARED, "dump/api/p46_c37_2026-09-07_2026-09-09", 15224, 5583],
    ["20260603_064324__2917602.jpg", "person", PERSON, "inf/rawp23", 7643, 2814],
    ["20260603_071055__2917767.jpg", "person", PERSON, "inf/rawp23", 7643, 2814],
    ["20260608_001021__2937183.jpg", "person", PERSON, "inf/rawp23", 7643, 2814],
    ["20260608_050611__2938953.jpg", "person", PERSON, "inf/rawp23", 7643, 2814],
    ["20260608_082202__2940126.jpg", "person", PERSON, "inf/rawp23", 7643, 2814],
    ["20260609_041332__2942952.jpg", "person", PERSON, "inf/rawp23", 7643, 2814],
    ["20260611_091132__2953365.jpg", "person", PERSON, "inf/rawp23", 7643, 2814],
    ["20260616_225828__2975505.jpg", "person", PERSON, "inf/rawp23", 7589, 2766],
    ["20260625_093146__3006885.jpg", "person", PERSON, "inf/rawp23", 15189, 5551],
    ["20260715_095043__3106005.jpg", "person", PERSON, "inf/rawp23", 15320, 5421],
    ["20260623_020133__3001143.jpg", "person", PERSON, "inf/rawp23", 15058, 5418],
    ["20260612_025551__2955429.jpg", "person", PERSON, "inf/rawp23", 7643, 2814],
    ["20260622_232402__3000207.jpg", "person", PERSON, "inf/rawp23", 15058, 5418],
    ["20260626_001712__3007383.jpg", "person", PERSON, "inf/rawp23", 15189, 5551],
    ["20260623_000502__3000450.jpg", "person", PERSON, "inf/rawp23", 15058, 5418],
  ];
  window.GOLD_FRAMES = {
    rule: "15 shared (good telehandler + good mixer) + 15 person (good, no unjudged); 10 spaced + 5 smallest-box per half",
    counts: {shared: 15, person: 15},
    frames: rows.map(function (r) {
      return {
        id: r[0], set: r[1], dataset: r[2],
        src: "/Datasets/" + r[2] + "/images/" + r[3] + "/" + r[0],
        width: r[4], height: r[5],
      };
    }),
  };
})();
