// The tiny picture left of each food. Two parts:
//   1. FOOD_ART: small flat drawings (32×32 SVG).
//   2. FOOD_RULES: which words in a name mean which drawing. The FIRST match wins, so order
//      matters: "avocado sandwich" is a sandwich, "chicken baked in olive oil" is chicken.
// It only looks at the name (nothing is stored), so old entries get pictures too, and a wrong
// one is fixed by editing a rule. No match = the generic plate.

const FOOD_ART = {
  // --- the everyday ones ---
  bread: '<path d="M7 14c-3-1-3-8 3-8h12c6 0 6 7 3 8v10a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2z" fill="#b9753a"/><path d="M9.500 13c-2.500-.8-2-4.800 1-4.800h11c3 0 3.500 4 1 4.800v9.500a1.300 1.300 0 0 1-1.300 1.300H10.800a1.300 1.300 0 0 1-1.300-1.300z" fill="#f3d3a0"/><path d="M13 13.500h2M18 16.500h2M13.500 19.500h2" stroke="#d9a868" stroke-width="1.500" stroke-linecap="round"/>',
  pita: '<circle cx="16" cy="16" r="11" fill="#d9a662"/><circle cx="16" cy="15.500" r="9.500" fill="#f2d6a4"/><g fill="#cf9a55"><circle cx="12" cy="12.500" r="1.600"/><circle cx="19" cy="11.500" r="1.200"/><circle cx="20.500" cy="17" r="1.700"/><circle cx="14" cy="19" r="1.300"/></g>',
  chicken: '<path d="M18.500 18.500l5 5" stroke="#f4ead8" stroke-width="3.600" stroke-linecap="round"/><circle cx="25.500" cy="23" r="2.300" fill="#f4ead8"/><circle cx="23" cy="25.500" r="2.300" fill="#f4ead8"/><path d="M6.500 8.500c3.500-4 10-3.500 13 .5 2.800 3.700 2.300 8.300.3 10.800-2.500 2.300-7 2.800-10.800.200C4.800 17 3.500 12 6.500 8.500z" fill="#c9742f"/><path d="M8.500 11c1.300-2.200 3.800-3 6-2.300" stroke="#eda95f" stroke-width="2" stroke-linecap="round" fill="none"/>',
  egg: '<path d="M16 4.500c5 0 9.500 7 9.500 13S21.500 27.500 16 27.500 6.500 23.500 6.500 17.500s4.500-13 9.500-13z" fill="#fff7ea" stroke="#dcc7a4"/><circle cx="16" cy="18" r="5" fill="#ffb52e"/><path d="M13.500 16.500c.6-.9 1.400-1.300 2.300-1.300" stroke="#ffe09a" stroke-width="1.400" stroke-linecap="round" fill="none"/>',
  hummus: '<path d="M4 14h24c0 7-5 12-12 12S4 21 4 14z" fill="#4f8fc0"/><ellipse cx="16" cy="14" rx="12" ry="5" fill="#ecd2a0"/><path d="M10 14.200c1.500-2.500 9-3 11-.7 1.200 1.800-4 3-7 2-1.500-.6-.8-1.700 1.500-1.700" stroke="#c99f57" stroke-width="1.400" stroke-linecap="round" fill="none"/><circle cx="20.500" cy="15.500" r="1" fill="#c4452b"/>',
  salami: '<circle cx="19.500" cy="18.500" r="8.500" fill="#8f2d2b"/><circle cx="19.500" cy="18.500" r="7.200" fill="#c94f49"/><circle cx="12" cy="12.500" r="8.500" fill="#8f2d2b"/><circle cx="12" cy="12.500" r="7.200" fill="#d9625b"/><g fill="#f7cfc8"><circle cx="9.500" cy="10" r="1.200"/><circle cx="14" cy="9.500" r="1"/><circle cx="12.500" cy="13.500" r="1.300"/><circle cx="8.500" cy="14.500" r="1"/><circle cx="15.500" cy="15" r=".9"/><circle cx="22.500" cy="20" r="1.200"/><circle cx="19.500" cy="23" r="1"/></g>',
  yogurt: '<path d="M7.500 11h17l-2 14.500a2 2 0 0 1-2 1.700h-9a2 2 0 0 1-2-1.700z" fill="#f7f8fc" stroke="#c9d1e2"/><path d="M8.300 15.500h15.400l-.9 6.500H9.200z" fill="#5b8def"/><rect x="6" y="8" width="20" height="3.600" rx="1.500" fill="#c3cfe6"/><path d="M20 8l4-4.500" stroke="#9aa9c7" stroke-width="2" stroke-linecap="round"/>',
  cottage: '<path d="M6 14h20l-2 11a2.200 2.200 0 0 1-2.200 1.800H10.200A2.200 2.200 0 0 1 8 25z" fill="#3fa56b"/><g fill="#fffdf6" stroke="#ddd6c4" stroke-width=".7"><circle cx="9.500" cy="12.500" r="3"/><circle cx="14" cy="10.500" r="3.300"/><circle cx="19" cy="10.700" r="3.200"/><circle cx="23" cy="12.800" r="2.800"/><circle cx="16.500" cy="13" r="2.900"/></g><rect x="5" y="13.500" width="22" height="2.800" rx="1.400" fill="#eef4ef"/>',
  cheese: '<path d="M4 17L21 7c4 .5 7 4 7 10z" fill="#ffd869"/><path d="M4 17h24v7.500a1.500 1.500 0 0 1-1.500 1.500h-21A1.500 1.500 0 0 1 4 24.500z" fill="#f7b92e"/><g fill="#d99410"><circle cx="10" cy="21.500" r="1.900"/><circle cx="18" cy="20" r="1.400"/><circle cx="22.500" cy="23" r="1.700"/></g>',
  ricecake: '<ellipse cx="16" cy="21" rx="11" ry="5" fill="#c8a877"/><rect x="5" y="17" width="22" height="4" fill="#c8a877"/><ellipse cx="16" cy="17" rx="11" ry="5" fill="#f1e2c4"/><ellipse cx="16" cy="13" rx="11" ry="5" fill="#d3b586"/><ellipse cx="16" cy="11.500" rx="11" ry="5" fill="#f8edd6"/><g fill="#d8bf93"><circle cx="11" cy="11" r="1.100"/><circle cx="15" cy="13.300" r="1.100"/><circle cx="17" cy="9.500" r="1.100"/><circle cx="21" cy="12" r="1.100"/></g>',
  honey: '<rect x="8" y="5" width="16" height="4.500" rx="1.500" fill="#8a5a2b"/><path d="M8.500 9.500h15c2 1.500 2.500 3 2.500 5V24a3 3 0 0 1-3 3H9a3 3 0 0 1-3-3v-9.500c0-2 .5-3.500 2.500-5z" fill="#f5a623"/><rect x="9" y="15" width="14" height="7" rx="1.500" fill="#fff1cf"/><path d="M16 16.200l2.200 1.200v2.300L16 21l-2.200-1.300v-2.300z" fill="#f5a623"/>',
  nuts: '<path d="M12 5c5 4 7.500 9 5 14-2 3.500-7.500 3.800-9.700.5C4.500 15 7.500 9 12 5z" fill="#b06a32"/><path d="M12 9c-1.500 3-2 6.500-1 10M14.500 11.500c.5 2.500.3 5-.8 7" stroke="#8a4d20" stroke-width="1.100" stroke-linecap="round" fill="none"/><path d="M25.500 11c1.500 6 0 11.500-4.500 14-3.500 1.700-7.300-1-7-4.700.4-5 6-8 11.500-9.300z" fill="#cb8445"/><path d="M23 14.500c-2.500 2.200-4.700 5-5.500 8" stroke="#99592a" stroke-width="1.100" stroke-linecap="round" fill="none"/>',
  wrap: '<path d="M9 6.500c4-3 10-3 14 0L19.500 27h-7z" fill="#f0d3a0"/><path d="M9 6.500c4-3 10-3 14 0-1 3.500-13 3.500-14 0z" fill="#7dba53"/><circle cx="13.500" cy="6.700" r="1.500" fill="#e5533d"/><circle cx="18.500" cy="6.300" r="1.500" fill="#e5533d"/><path d="M10.700 16.500l10.600-3.500L19.500 27h-7z" fill="#e4e8ef"/>',
  cucumber: '<path d="M5.500 20.500C4 17 17 4.500 22 5c5.500.7 6 6 2.500 10S9.500 28 5.500 20.500z" fill="#3f8f3f"/><path d="M9 20c3-5 8-9.500 13.500-11.500" stroke="#7cc26b" stroke-width="1.600" stroke-linecap="round" fill="none"/><circle cx="21.500" cy="21.500" r="6" fill="#3f8f3f"/><circle cx="21.500" cy="21.500" r="4.700" fill="#cfeeb4"/><g fill="#8cc571"><circle cx="21.500" cy="19.300" r=".8"/><circle cx="19.600" cy="22.300" r=".8"/><circle cx="23.400" cy="22.300" r=".8"/></g>',
  tomato: '<circle cx="16" cy="18" r="10" fill="#e4432f"/><path d="M9.500 15.500c.8-2 2-3 3.500-3.500" stroke="#ff9483" stroke-width="1.800" stroke-linecap="round" fill="none"/><path d="M16 10.500l-5-2.300 3.600-.5L16 4l1.400 3.700 3.600.5z" fill="#3f9142" stroke="#3f9142" stroke-linejoin="round"/>',
  rice: '<path d="M5.500 16C6 9.500 11 7 16 7s10 2.500 10.500 9z" fill="#fffdf7" stroke="#d9d4c5" stroke-width=".8"/><path d="M11 12.500l1.500-.8M15 10.300l1.700.5M19.500 12.700l1.500.8M15 14l1.700-.6" stroke="#cbc4af" stroke-width="1.300" stroke-linecap="round"/><path d="M4 16h24c0 6-4.500 10.500-9 10.500h-6C8.500 26.500 4 22 4 16z" fill="#d6503f"/>',
  tofu: '<path d="M5 12l11-5 11 5-11 5z" fill="#fffaf0"/><path d="M5 12l11 5v10L5 22z" fill="#efe1c3"/><path d="M27 12l-11 5v10l11-5z" fill="#dcc79d"/>',
  sandwich: '<path d="M4 13c0-4.500 5-7 12-7s12 2.500 12 7z" fill="#d9964a"/><path d="M10 9l2 2.500M15 8l2 2.500M20 8.500l2 2.500" stroke="#f3cf94" stroke-width="1.500" stroke-linecap="round"/><path d="M3.500 14.500c2-2 4 1.500 6.200 0s4 1.500 6.300 0 4 1.500 6.300 0 4.200 2 6.200 0v3h-25z" fill="#69b34c"/><rect x="4.500" y="16.800" width="23" height="3" rx="1.200" fill="#d9625b"/><path d="M4 20.500h24v2a3.500 3.500 0 0 1-3.500 3.500h-17A3.500 3.500 0 0 1 4 22.500z" fill="#d9964a"/>',
  salad: '<path d="M8 15c-3-5 2-9 5-6 1-5 8-4 8 0 4-2 7 2 4 6z" fill="#6dbb4f"/><path d="M12 14c0-3 1-5 2.500-6M19 14c.5-2 1.500-3.500 3-4" stroke="#3f8f3f" stroke-width="1.200" stroke-linecap="round" fill="none"/><circle cx="11.500" cy="13" r="2.600" fill="#e4432f"/><circle cx="21" cy="13.300" r="2.400" fill="#f5a623"/><path d="M4 15h24c0 7-5 11.500-12 11.500S4 22 4 15z" fill="#e9edf4"/><path d="M6 19.500h20" stroke="#c4ccda" stroke-width="1.300"/>',
  dumpling: '<path d="M3.500 21.500C4 13 9.500 8 16 8s12 5 12.500 13.500c.1 2.300-24.900 2.300-25 0z" fill="#f6e6c8"/><path d="M3.500 21.500c.1 3.500 24.900 3.500 25 0-3 1.300-22 1.300-25 0z" fill="#c98f4c"/><path d="M9.500 11.500c.3 1.800 0 3.200-1 4.500M13.700 9.200c.4 2 .3 3.800-.4 5.300M18.300 9.200c-.4 2-.3 3.800.4 5.300M22.500 11.500c-.3 1.800 0 3.200 1 4.500" stroke="#d2b27c" stroke-width="1.400" stroke-linecap="round" fill="none"/>',
  schnitzel: '<path d="M6 11c3-5.500 9-3.500 12.500-3s8 1.500 8 7-3.500 6-6.500 8.500-8.500 3.500-11.500 0S3.500 16 6 11z" fill="#c67a24"/><path d="M8 12c2.300-3.800 7-2.300 10-1.900s6 1.200 6 5-2.800 4.500-5.200 6.500-6.500 2.500-8.800 0S6 15.500 8 12z" fill="#eaa948"/><g fill="#c67a24"><circle cx="12" cy="14" r="1"/><circle cx="17" cy="13" r="1"/><circle cx="20.500" cy="16.500" r="1"/><circle cx="14.500" cy="18.500" r="1"/><circle cx="10.500" cy="18" r=".8"/></g>',

  // --- less common, still recognisable ---
  meat: '<path d="M6 13c1-6 9-8 15-6s8 8 5 13-9 7-14 5S5 18 6 13z" fill="#f3d9cf"/><path d="M8 13.500c1-4.500 7.500-6 12.500-4.500s6 6.500 4 10-7.500 5.500-11.500 4S7 17.500 8 13.500z" fill="#b8433a"/><circle cx="13" cy="14" r="2.600" fill="#f3e4d8"/><path d="M18 13.500c2 1 3 2.700 2.700 4.700" stroke="#dc8278" stroke-width="1.500" stroke-linecap="round" fill="none"/>',
  burger: '<path d="M5 13c0-5 5-8 11-8s11 3 11 8z" fill="#dc9440"/><g fill="#fbe3b4"><circle cx="12" cy="9" r=".9"/><circle cx="17" cy="8" r=".9"/><circle cx="21" cy="10.500" r=".9"/></g><path d="M4 14h24v2.500H4z" fill="#69b34c"/><rect x="4.500" y="16.500" width="23" height="4" rx="1.500" fill="#77402a"/><path d="M5 17l6 0-3 2.500z" fill="#ffc93c"/><path d="M5 21.500h22v1.500a4 4 0 0 1-4 4H9a4 4 0 0 1-4-4z" fill="#dc9440"/>',
  fish: '<path d="M3.500 16C8 9.500 17 9.500 22 16c-5 6.500-14 6.500-18.500 0z" fill="#5a9bd0"/><path d="M21 16l7.500-5.500c-1.200 3.500-1.200 7.500 0 11z" fill="#3f7fb5"/><circle cx="9" cy="14.800" r="1.200" fill="#fff"/><path d="M13.500 12.500c1.300 2.200 1.300 4.800 0 7" stroke="#cfe5f6" stroke-width="1.300" stroke-linecap="round" fill="none"/>',
  pizza: '<path d="M4 9.500C11 5 21 5 28 9.500L16 28z" fill="#ffcf5a"/><path d="M4 9.500C11 5 21 5 28 9.500l-1.600 2.500C20 8.300 12 8.300 5.600 12z" fill="#c9812f"/><g fill="#d8432f"><circle cx="13" cy="14" r="2.100"/><circle cx="19.500" cy="14.500" r="2"/><circle cx="16" cy="20.500" r="1.900"/></g>',
  pasta: '<path d="M6 15c0-5 4.500-8 10-8s10 3 10 8z" fill="#f7d27a"/><path d="M8 14c1-4 5-5.500 8-5M12 14.500c.5-3 4-4 7-3.500M17 14.500c1-1.800 3.500-2.300 6-1.500" stroke="#d49f35" stroke-width="1.300" stroke-linecap="round" fill="none"/><circle cx="16" cy="9" r="2.700" fill="#d8432f"/><path d="M4 15h24c0 6-4.500 11-12 11S4 21 4 15z" fill="#4f8fc0"/>',
  pastry: '<path d="M4 23L16 6l12 17c.5 1.500-.5 2.500-2 2.500H6c-1.500 0-2.500-1-2-2.500z" fill="#d8943f"/><path d="M9.500 20.500L16 11l6.500 9.500z" fill="#efbd6f"/><g fill="#fff0cf"><circle cx="14" cy="17.500" r=".9"/><circle cx="17.500" cy="15.500" r=".9"/><circle cx="18.500" cy="19" r=".9"/></g>',
  avocado: '<path d="M16 4c4 0 5 4 6.500 8S26 27.500 16 27.500 8 16 9.500 12 12 4 16 4z" fill="#3f7a36"/><path d="M16 6.500c2.500 0 3.300 3 4.500 6.500s2.500 12-4.500 12-5.700-8.500-4.500-12 2-6.500 4.500-6.500z" fill="#dcea9a"/><circle cx="16" cy="19" r="3.900" fill="#8a5a2b"/>',
  potato: '<path d="M7 12c3-6 11-7 16-3s4 12-1 15.500-12 2-15-2S5 15.500 7 12z" fill="#c89a5b"/><g fill="#9c7038"><circle cx="13" cy="13" r="1"/><circle cx="19.500" cy="12" r="1"/><circle cx="17" cy="18" r="1"/><circle cx="11.500" cy="19" r="1"/><circle cx="22" cy="18" r="1"/></g>',
  veg: '<path d="M20 11.500L8 27c-2 1.500-4-.5-3-3L16 9.500z" fill="#f08a2c"/><path d="M12.500 16l2.500 1.800M9.500 20.500l2.300 1.700" stroke="#c96413" stroke-width="1.300" stroke-linecap="round"/><path d="M18 10.500C16 7 18 4 20 4c.5 2 0 4 0 5 1.500-2.500 4.500-3.500 7-2-1 2.500-3.500 3.500-5.500 3.500 2 .5 4 1.500 4.500 3.500-3 1-6-.5-8-3.500z" fill="#4c9a45"/>',
  orange: '<circle cx="16" cy="17.500" r="10" fill="#f58a1f"/><circle cx="16" cy="17.500" r="7.800" fill="#ffc470"/><g stroke="#f58a1f" stroke-width="1.300"><path d="M16 10v15M9.500 13.700l13 7.600M22.500 13.700l-13 7.600"/></g><path d="M16 8c0-3 2.500-4.500 5.500-4-.5 3-2.500 4.500-5.500 4z" fill="#4c9a45"/>',
  fruit: '<path d="M16 10c3-2.500 10-1.500 10 6s-4.500 11.500-7 11.500c-1.300 0-2-.6-3-.6s-1.700.6-3 .6c-2.500 0-7-4-7-11.500S13 7.500 16 10z" fill="#dc3f3a"/><path d="M9.500 14c.5-1.500 1.500-2.200 2.700-2.400" stroke="#ff9d96" stroke-width="1.700" stroke-linecap="round" fill="none"/><path d="M16 10c0-2.500.5-4 1.500-5.500" stroke="#7a4a22" stroke-width="1.600" stroke-linecap="round" fill="none"/><path d="M18 7.500c1-2.500 3.500-3 5.500-2.500-.8 2.200-3 3.300-5.500 2.500z" fill="#4c9a45"/>',
  banana: '<path d="M7 6.500c1-.8 2.300-.6 2.700.5C11 15 17 20 25.500 20.500c1.300.2 1.700 1.700.8 2.500C18 29 5 21 7 6.500z" fill="#ffd23f"/><path d="M8.500 9c1 8 7 13.500 15.500 14" stroke="#d9a51c" stroke-width="1.300" stroke-linecap="round" fill="none"/><path d="M7 6.500l.3-2 2 .3.400 2.200z" fill="#7a4a22"/>',
  berry: '<path d="M16 27.500C9 24 5.500 17.500 7 12.500c1.500-3.500 6-3.500 9-2 3-1.500 7.500-1.500 9 2 1.500 5-2 11.500-9 15z" fill="#e23b4e"/><g fill="#ffd9a0"><circle cx="12" cy="15" r=".9"/><circle cx="16" cy="17.500" r=".9"/><circle cx="20" cy="15" r=".9"/><circle cx="13.500" cy="20.500" r=".9"/><circle cx="18.500" cy="20.500" r=".9"/></g><path d="M16 11.500L9.500 8.500l4.500-.8L16 4l2 3.700 4.500.8z" fill="#4c9a45"/>',
  cereal: '<g fill="#d99440"><circle cx="10" cy="12.500" r="3"/><circle cx="16" cy="10.500" r="3.200"/><circle cx="22" cy="12.500" r="3"/></g><g fill="#fff7e6"><circle cx="10" cy="12.500" r="1"/><circle cx="16" cy="10.500" r="1.100"/><circle cx="22" cy="12.500" r="1"/></g><path d="M4 14.500h24c0 7-5 12-12 12S4 21.500 4 14.500z" fill="#8f7ad6"/><path d="M4 14.500h24c0 1-.1 1.800-.3 2.500H4.300A12 12 0 0 1 4 14.500z" fill="#fffdf6"/>',
  milk: '<path d="M10 11l2-5h8l2 5v14.500a1.500 1.500 0 0 1-1.500 1.500h-9a1.500 1.500 0 0 1-1.500-1.500z" fill="#f7f9fd" stroke="#c3cede"/><rect x="11.500" y="3.500" width="9" height="3" rx="1" fill="#5b8def"/><path d="M10 16h12v6H10z" fill="#5b8def"/>',
  shake: '<path d="M9 9.500h14L21.500 26a1.800 1.800 0 0 1-1.800 1.500h-7.400A1.800 1.800 0 0 1 10.500 26z" fill="#3c4660"/><path d="M9.700 15.500h12.600l-.7 6.500H10.400z" fill="#ffb52e"/><rect x="8" y="6" width="16" height="4" rx="1.500" fill="#6c7896"/><rect x="17" y="3" width="4" height="3.500" rx="1" fill="#6c7896"/>',
  coffee: '<path d="M6 11h16v8a7 7 0 0 1-7 7h-2a7 7 0 0 1-7-7z" fill="#f7f8fc" stroke="#c9d1e2"/><path d="M22 13h2a3.500 3.500 0 0 1 0 7h-2" fill="none" stroke="#c9d1e2" stroke-width="2"/><ellipse cx="14" cy="11.500" rx="7.500" ry="2" fill="#7a4a22"/><path d="M11 8c-1-1.500 1-2.500 0-4M16 8c-1-1.500 1-2.500 0-4" stroke="#b0a294" stroke-width="1.400" stroke-linecap="round" fill="none"/>',
  drink: '<path d="M8 8h16l-2 18a1.800 1.800 0 0 1-1.800 1.500h-8.400A1.800 1.800 0 0 1 10 26z" fill="#d9ecfa" stroke="#a8c8e0"/><path d="M8.700 14h14.600L22 26a1.500 1.500 0 0 1-1.500 1.300h-9A1.500 1.500 0 0 1 10 26z" fill="#4fa9e2"/><path d="M17 14l3-10.500h4" stroke="#e4432f" stroke-width="1.700" stroke-linecap="round" stroke-linejoin="round" fill="none"/>',
  beer: '<path d="M22 13h2.500a2.500 2.500 0 0 1 2.500 2.500v4a2.500 2.500 0 0 1-2.500 2.500H22" fill="none" stroke="#d3dae6" stroke-width="2.200"/><rect x="7" y="10" width="15" height="17" rx="2" fill="#f5a623"/><path d="M11.500 16v7M17.500 16v7" stroke="#ffd58a" stroke-width="1.700" stroke-linecap="round"/><path d="M6 11.500C5 8 8 6.500 10 7.500c1-3 6-3 7 0 3-1.500 6 .5 5 4z" fill="#fffaf0" stroke="#e3dccb" stroke-width=".7"/>',
  bar: '<path d="M3.500 11l2 1.700-2 1.700 2 1.700-2 1.700 2 1.700-2 1.500h11V9.500h-11z" fill="#6a56c9"/><rect x="13" y="9.500" width="15.500" height="11.500" rx="2" fill="#7a4a22"/><path d="M18 9.500V21M23.300 9.500V21" stroke="#5b3414" stroke-width="1.300"/><g fill="#d9a35c"><circle cx="15.500" cy="13" r=".9"/><circle cx="20.700" cy="17" r=".9"/><circle cx="26" cy="13" r=".9"/></g>',
  chips: '<path d="M8 6h16l1.500 19.500c0 1-.7 1.500-1.500 1.500H8c-.8 0-1.500-.5-1.500-1.500z" fill="#e4572e"/><path d="M7.700 9.500h16.600L24 6H8z" fill="#b53c18"/><path d="M11 21l5-8.500L21 21c-3 1.800-7 1.800-10 0z" fill="#ffc93c"/><circle cx="15" cy="18.500" r=".9" fill="#d9861c"/><circle cx="17.700" cy="20" r=".8" fill="#d9861c"/>',
  cookie: '<circle cx="16" cy="16" r="11" fill="#d39a55"/><g fill="#5b3414"><circle cx="12" cy="12" r="1.900"/><circle cx="19.500" cy="11.500" r="1.600"/><circle cx="21" cy="18" r="1.900"/><circle cx="14.500" cy="20.500" r="1.800"/><circle cx="9.500" cy="17.500" r="1.200"/></g>',
  chocolate: '<path d="M7 5h18v14H7z" fill="#5f3517"/><path d="M13 5v14M19 5v14M7 12h18" stroke="#3f210c" stroke-width="1.400"/><path d="M6 16l3 1.700 3-1.700 3 1.700 3-1.700 3 1.700 3-1.700 2 1v9a1.500 1.500 0 0 1-1.500 1.500h-17A1.500 1.500 0 0 1 6 26z" fill="#d8433f"/>',
  cake: '<path d="M4 15.500L21 7c4 1 7 4.500 7 8.500z" fill="#ffd9e2"/><path d="M4 15.500h24V25a1.500 1.500 0 0 1-1.500 1.500h-21A1.500 1.500 0 0 1 4 25z" fill="#f2c98a"/><path d="M4 15.500h24v2.500H4zM4 21h24v2H4z" fill="#f48aa5"/><circle cx="19.500" cy="7" r="2.500" fill="#e23b4e"/>',
  icecream: '<path d="M9.500 15h13L16 28.500z" fill="#d99a4e"/><path d="M12 15l6 8.500M20 15l-6 8.500" stroke="#b67a32" stroke-width="1.100"/><path d="M8 15c-1.500-1-1-3 .5-3.500C8.500 7 11.500 4 16 4s7.500 3 7.500 7.500c1.500.5 2 2.500.5 3.500z" fill="#ff9fb5"/><path d="M12 9c.7-1.500 1.700-2.200 3-2.400" stroke="#ffe0e8" stroke-width="1.600" stroke-linecap="round" fill="none"/>',
  peanutbutter: '<rect x="8" y="5" width="16" height="4.500" rx="1.500" fill="#d8433f"/><path d="M8.500 9.500h15c2 1.500 2.500 3 2.500 5V24a3 3 0 0 1-3 3H9a3 3 0 0 1-3-3v-9.500c0-2 .5-3.500 2.500-5z" fill="#b9783a"/><rect x="8" y="14.500" width="16" height="8" rx="1.500" fill="#fff1d6"/><path d="M11.500 18.500c0-2.200 3-2.200 4.500-.8 1.500-1.400 4.500-1.400 4.500.8s-3 2.200-4.500.8c-1.500 1.400-4.500 1.400-4.500-.8z" fill="#d39a55"/>',
  soup: '<path d="M12 9.500c-1-1.700 1-2.700 0-4.500M17 9.500c-1-1.700 1-2.700 0-4.500" stroke="#b0a294" stroke-width="1.500" stroke-linecap="round" fill="none"/><path d="M4 14h24c0 7-5 12-12 12S4 21 4 14z" fill="#4f8fc0"/><ellipse cx="16" cy="14" rx="12" ry="3.500" fill="#ef8f35"/><circle cx="12.500" cy="14" r="1.200" fill="#4c9a45"/><circle cx="19" cy="13.500" r="1.200" fill="#ffd9a0"/>',
  sauce: '<path d="M14.500 4h3l1 5h-5z" fill="#d8433f"/><path d="M12 9h8c2.500 2 3.500 4 3.500 7v9a2.500 2.500 0 0 1-2.500 2.500H11A2.500 2.500 0 0 1 8.500 25v-9c0-3 1-5 3.500-7z" fill="#ec6a3c"/><rect x="8.500" y="16" width="15" height="6.500" fill="#fff1d6"/><path d="M16 17c1.500 1.700 1.900 2.500 1.900 3.200a1.900 1.900 0 0 1-3.800 0c0-.7.4-1.500 1.900-3.200z" fill="#d8433f"/>',
  oil: '<rect x="13" y="3" width="6" height="4" rx="1" fill="#7a5a22"/><path d="M13.500 7h5v3.500c3 1.500 4.500 3.500 4.500 6.500v8a2.500 2.500 0 0 1-2.500 2.500h-9A2.500 2.500 0 0 1 9 25v-8c0-3 1.500-5 4.500-6.500z" fill="#a9b83a"/><rect x="9" y="17" width="14" height="6" fill="#f7f3d6"/><ellipse cx="16" cy="20" rx="2.500" ry="1.800" fill="#6f8a2a"/>',

  // --- no idea what it is ---
  quick: '<circle cx="16" cy="16" r="11" fill="#8e8e93" opacity=".22"/><path d="M17.500 7.500l-7 10h4.700L14 24.500l7.500-10.500h-5z" fill="#ff9f0a"/>',
  plate: '<circle cx="16" cy="16" r="8.500" fill="#e9edf4" stroke="#b9c2d2"/><circle cx="16" cy="16" r="5" fill="#fff" stroke="#d4dbe7"/><path d="M4.500 7v4.500M3 7v3.500a1.500 1.500 0 0 0 3 0V7M4.500 12v13" stroke="#8b95a8" stroke-width="1.300" stroke-linecap="round" fill="none"/><path d="M28 25V7c-2 1.500-2.500 5-2 9h2" stroke="#8b95a8" stroke-width="1.400" stroke-linecap="round" stroke-linejoin="round" fill="none"/>',
};

// English words match whole words (plurals included). JavaScript's \b doesn't understand
// Hebrew, so Hebrew is matched anywhere in the name; short words that also appear inside
// longer ones ("דג" fish in "דגנים" cereal) are wrapped in he() = "not touching other letters".
const he = (w) => `(?:^|[^א-ת])(?:${w})(?![א-ת])`;
const rule = (art, en, heb) => [art, new RegExp([en && `\\b(?:${en})(?:s|es)?\\b`, heb].filter(Boolean).join("|"), "i")];
const FOOD_RULES = [
  rule("quick", "", "^quick add$"),
  // Whole dishes first: their names also list what's inside.
  rule("bar", "protein bar|energy bar|snack bar|granola bar|rxbar", "חטיף חלבון|חטיף אנרגיה|חטיף גרנולה"),
  rule("shake", "(?:protein|protien) (?:drink|shake|powder)|shake|whey", "שייק|אבקת חלבון|משקה חלבון"),
  rule("ricecake", "rice cake|rice cracker", "פריכיו|פריכית"),
  rule("burger", "burger|hamburger|cheeseburger", "המבורגר"),
  rule("pizza", "pizza", "פיצה"),
  rule("pastry", "bureka|boureka|borek|croissant|pastry|pastries|pie|jachnun|malawach", "בורקס|קרואסון|מאפה|ג'חנון|מלווח|סמבוסק"),
  rule("dumpling", "dumpling|gyoza|spring roll|egg roll|wonton|dim sum|sushi", "גיוזה|כיסונ|אגרול|סושי|קרפלך"),
  rule("soup", "soup|ramen|stew", "מרק|ראמן"),
  rule("wrap", "tortilla|wrap|burrito|taco|shawarma", "טורטיי?ה|טורייה|לאפה|שווארמה"),
  rule("sandwich", "sandwich|baguette|toast|sub|hot dog", "כריך|סנדוויץ|סנדביץ|בגט|באגט|טוסט"),
  rule("salad", "salad", "סלט"),
  rule("pasta", "pasta|spaghetti|noodle|gnocchi|lasagna|ravioli|italian (?:dinner|food)", "פסטה|ספגטי|אטריו|ניוקי|לזניה|רביולי|נודלס"),
  rule("schnitzel", "schnitzel|shnitzel|nugget|tender|chicken finger", "שניצל|נאגטס|קציצת ירק"),
  rule("salami", "salami|pastrami|ham|sausage|pepperoni|cold cut|bacon", "סלמי|פסטרמה|נקניק|קבנוס"),
  // Dairy and spreads
  rule("cottage", "cottage", "קוטג"),
  rule("icecream", "ice cream|gelato|popsicle", "גלידה|ארטיק"),
  rule("yogurt", "yogh?urt|skyr|danone|pudding", "יוגורט|דנונה|סקיר|יופלה|מולר|לאבנה"),
  rule("peanutbutter", "peanut butter|almond butter|nutella", "חמאת בוטנים|חמאת שקדים|ממרח שוקולד"),
  rule("honey", "honey|jam|maple syrup|silan", `${he("ו?דבש")}|ריבה|סילאן|מעדן פרי`),
  rule("hummus", "hummus|houmous|tahini|tehina", "חומוס|טחינה"),
  // Bread
  rule("ricecake", "cracker|pretzel|crispbread", "קרקר|ביגלה|בייגלה|מצה|לחמית"),
  rule("pita", "pita|flatbread", "פיתה|פיתות"),
  rule("cereal", "cereal|cornflakes|granola|oat|oatmeal|porridge|muesli", "קורנפלקס|ברנפלקס|גרנולה|שיבולת שועל|דייסה|דגני בוקר|מוזלי"),
  rule("bread", "bread|bun|roll|bagel|challah|focaccia|ciabatta|dough", "לחם|לחמני|חלה|פוקצ|ג'בטה|בצק"),
  // Protein
  rule("chicken", "chicken|turkey|wing|drumstick", "עוף|פרגי|הודו|כנפיים"),
  rule("egg", "egg|omelette|omelet|shakshuka", "ביצה|ביצים|חביתה|שקשוקה"),
  rule("cheese", "cheese|feta|mozzarella|parmesan|halloumi|cheddar|gouda", "גבינ|פטה|מוצרלה|פרמזן|חלומי|בולגרית|עמק|גלבוע"),
  rule("fish", "tuna|salmon|fish|sardine|shrimp|cod|tilapia", `טונה|סלמון|סרדינ|${he("ו?דגי?ם?|אמנון|דניס|לברק")}`),
  rule("meat", "beef|steak|meat|meatball|kebab|kabab|lamb|veal|brisket|pork", "בקר|קבב|סטייק|בשר|קציצ|כבש|אנטריקוט|אסאדו"),
  rule("tofu", "tofu|tempeh|seitan", "טופו|טמפה|סייטן"),
  // Sides, snacks, sweets
  rule("chips", "chips|crisps|dorito|bamba|bissli|popcorn|pringles|fitness snack|nacho", "צ'יפס|דוריטוס|במבה|ביסלי|תפוצ|פופקורן"),
  rule("potato", "potato|potatoe|fries", "תפוחי? אדמה|תפו\"א|בטטה|פירה"),
  rule("rice", "rice|quinoa|buckwheat|couscous|bulgur|lentil|bean|chickpea", `אורז|כוסמת|קינואה|קוסקוס|בורגול|פתיתים|עדשים|שעועית|${he("גרגירי חומוס")}`),
  rule("nuts", "peanut|almond|cashew|walnut|pecan|pistachio|nut|seed", "שקד|בוטנ|אגוז|קשיו|פקאן|פיסטוק|גרעינ|דליפקאן"),
  rule("chocolate", "chocolate|brownie|snickers|kinder|twix|kitkat|candy", "שוקולד|פסק זמן|כיף כף|בראוניז|ממתק|סוכרי"),
  rule("cake", "cake|muffin|cheesecake|pancake|waffle|donut|doughnut|tiramisu", "עוגה|עוגת|מאפין|פנקייק|וופל|סופגני"),
  rule("cookie", "cookie|biscuit|wafer", "עוגי|ביסקוויט|ופל"),
  // Fruit and vegetables
  rule("avocado", "avocado|guacamole", "אבוקדו"),
  rule("cucumber", "cucumber|pickle|zucchini", "מלפפון|קישוא"),
  rule("tomato", "tomato", "עגבני"),
  rule("banana", "banana", "בננה"),
  rule("orange", "orange|clementine|mandarin|grapefruit|tangerine|lemon", "תפוז|קלמנטינ|מנדרינ|אשכולית|לימון"),
  rule("berry", "strawberr(?:y|ie)|blueberr(?:y|ie)|berr(?:y|ie)|raspberr(?:y|ie)", "תות|אוכמני|פירות יער"),
  rule("fruit", "apple|fruit|pear|peach|grape|mango|melon|watermelon|date|pomegranate|pineapple|kiwi", `תפוח|אגס|אפרסק|ענב|מנגו|אבטיח|מלון|תמר|רימון|אננס|קיווי|${he("פרי|פירות")}`),
  // Drinks and things that go on top
  rule("coffee", "coffee|espresso|cappuccino|latte|tea", `קפה|אספרסו|קפוצ'ינו|${he("תה")}`),
  rule("beer", "beer", "בירה"),
  rule("milk", "milk", he("חלב")),
  rule("sauce", "sauce|ketchup|mayo|mayonnaise|mustard|pesto|dressing|spread|chili onion|salsa", "רוטב|קטשופ|מיונז|חרדל|פסטו|ממרח|סחוג"),
  rule("veg", "vegetable|veggie|carrot|pepper|onion|lettuce|broccoli|cauliflower|corn|spinach|mushroom|cabbage|pea", "ירקות|גזר|גמבה|פלפל|בצל|חסה|ברוקולי|כרובית|תירס|תרד|פטרי|כרוב|אפונה|חציל"),
  rule("drink", "water|juice|cola|coke|soda|drink|lemonade|wine", `מיץ|קולה|משקה|סודה|${he("מים|יין")}`),
  rule("oil", "oil|fat|butter|margarine", "שמן|חמאה|מרגרינה"),
];

function foodArt(name) {
  const text = String(name || "").trim();
  return FOOD_RULES.find(([, re]) => re.test(text))?.[0] || "plate";
}

// The picture itself. Decorative (the name is right next to it), so screen readers skip it.
const foodIcon = (name) =>
  `<span class="food-pic" aria-hidden="true"><svg viewBox="0 0 32 32">${FOOD_ART[foodArt(name)]}</svg></span>`;
