/**
 * nyairo Official Website Controller (v1.1.0 — Editorial Motion Edition)
 * - Circular clip-path View Transition theme switcher (Dark <-> Light) + meta theme-color sync
 * - Dual-layer Header Nav physics (hover magnetic pill + scrollspy spring lamp + scroll progress)
 * - Smooth container height morphing & directional slide transitions
 * - 6-Scene Real Desktop Stage with auto-play progress bar & hover pause
 * - 2D Gliding Floating Thumb & progress track on 6-phase Evolution Stepper
 * - IntersectionObserver staggered scroll reveal
 * - SPA 3-Column Documentation Router + Scrollspy TOC + accessible Ctrl+K Command Palette
 */

const STAGE_CAPTIONS = [
  [
    {
      kicker: '01 · 房间活画布',
      title: '东窗日光、四季物候与随身小手机同屏联动',
      desc: '房间光影随节气与时段流动，书桌、卧榻、餐厨与收音机皆可点击交互；右下角随时收纳慢信、心事与时光回忆。'
    },
    {
      kicker: '02 · 三模共处与 24h 作息',
      title: '同屋共处、跨午夜作息与流式交谈自然衔接',
      desc: '支持在「推门同屋 / 微信远聊 / 工作台并肩」间切换，作息条支持跨午夜安排与「今日临时放假」。'
    },
    {
      kicker: '03 · 街区、文稿与编辑器',
      title: '灯火街区地图、版本差异对照与咖啡馆编辑器实景',
      desc: '浏览内置风貌小镇与室内平面、逐行比对历史手记增删差异，或在深浅双色离线编辑器中自由布置空间。'
    }
  ],
  [
    {
      kicker: '01 · 房间光影活画布',
      title: '六处可点角落、二十四节气光线与桌面物件状态',
      desc: '东窗斜阳、收音机、灯具开关、茶杯水痕与共读书签实时映在二维房间画布上，推门即见此刻日常。'
    },
    {
      kicker: '02 · 三模共处对话台',
      title: '右栏直接同屋接话，下接 24 小时呼吸作息条',
      desc: '可从「推门同屋共处」一键切至「微信隔街远聊」或「工作台并肩查代码」，右下「随身小手机」四册归纳低频记录。'
    },
    {
      kicker: '03 · 窄窗伴读与独立立场',
      title: '可缩为窄窗伴读条，并保留「先各自选 · 再揭晓」盲选与主见',
      desc: '支持「今日临时放假」、环境微音开关与街角预订留货条，关窗重启后仍从离开那刻延续。'
    }
  ],
  [
    {
      kicker: '01 · 7 套风貌与全随机生成',
      title: '内置海滨、温泉、田园、街区，或一键生成全随机专属小镇',
      desc: '随包附带凪浦、汤川、穗村、栞泽等 7 套世界；顶部节气氛围条同步显示街灯、渡轮班次与拎物袋余量。'
    },
    {
      kicker: '02 · 室内平面图与图层筛选',
      title: '一键切到建筑平面图，按图层筛看街灯、渡轮与标点',
      desc: '支持定位 TA 或定位自己、展开房屋室内陈设与交互清单，并在商店闭店/开店错峰作息间真实步行往来。'
    },
    {
      kicker: '03 · 路线体检与隔离试住',
      title: '内置通路排查、沙盒试住一小时与世界编辑器入口',
      desc: '修改地图前可跑连通体检与零记忆污染的沙盒试住，满意再正式投入日常。'
    }
  ],
  [
    {
      kicker: '01 · 流式交谈与因果在场条',
      title: '话音逐字流式浮现，动作回执直接挂在气泡下方',
      desc: '顶部在场状态条实时交代此刻位置、姿态与手头忙碌缘由；不合心意的请求也会坦率拒绝、零客服套话。'
    },
    {
      kicker: '02 · 引用追问与历史检索',
      title: '点选过往任意一句话引用追问，或按关键词检索聊天',
      desc: '支持图片随行、多会话切换、重命名、「忘掉刚才那段」隐私擦除与完整对话记录导出。'
    },
    {
      kicker: '03 · 异步待回匣与跨端同源',
      title: '睡着或忙碌时先收进待回匣，也可与微信、Telegram 共享记忆',
      desc: '桌面端与外部通道共用同一份本地记忆库，手机上刚聊过的话回到电脑前依然记得。'
    }
  ],
  [
    {
      kicker: '01 · 随笔与受管文稿',
      title: '手记、参考资料与作品分版本保存，不错覆旧思绪',
      desc: '展开作品详情即可查看当前版本号、连载状态，以及附带的时间线留影与外部修订冲突提醒。'
    },
    {
      kicker: '02 · 逐行差异对比与未来留问',
      title: '任选两个历史版本红绿对照增删，并重读留给未来自己的问题',
      desc: '写下作品时留给未来重读的问题会在新版中亮起提示，对比 v2 到 v3 增删行数一眼了然。'
    },
    {
      kicker: '03 · 相册拾色与双人共读',
      title: '从旅途明信片提取试色卡，或在共读工作台折角记疑问',
      desc: '导入文本读物共读并保存停点书签，随时把半懂不懂的段落折角带回对话页详聊。'
    }
  ],
  [
    {
      kicker: '01 · 空间与物件一体化画布',
      title: '内置世界编辑器 0.4：框出房间结构，摆放可交互家具与器具',
      desc: '切换空间、物件、素材与规则四栏工具，直观摆放柜台、桌椅、饮水设备与导入自定义 PNG / SVG 贴图。'
    },
    {
      kicker: '02 · 通用交互与物理属性面板',
      title: '零代码勾选「能装东西、会冷热潮湿、可留字」，自动接入通用物理',
      desc: '右侧属性栏直接设定常温/冷藏/热源温区、盛放格位数、纸质品遇水性质与保鲜小时数，无需手写规则脚本。'
    },
    {
      kicker: '03 · 居民试运行与无损导出',
      title: '编辑器内直接隔离试住一小时并检查连通，一键导出世界包',
      desc: '深浅主题与桌面端保持同源观感，保存草稿带本地恢复副本与撤销重做，满意即导出差量世界包。'
    }
  ]
];

const STAGE_WORLD_PRESETS = {
  nagiura: {
    label: '凪浦 · 海滨小镇',
    title: '街区与房间 · 凪浦',
    dark: 'assets/screenshots/desktop-world-dark.webp?v=20261206-v110-1',
    light: 'assets/screenshots/desktop-world-light.webp?v=20261206-v110-1',
    alt: 'nyairo 桌面端：凪浦海滨小镇街区总图',
    desc: '默认临海小镇「凪浦」含 17 处海湾与坡道地点，支持免选风貌一键生成全随机专属世界、按 4 种地形种子生成或用离线编辑器自由布置。'
  },
  onsawa: {
    label: '汤川 · 山间温泉',
    title: '街区与房间 · 汤川',
    dark: 'assets/screenshots/desktop-world-onsawa-dark.webp?v=20261206-v110-1',
    light: 'assets/screenshots/desktop-world-onsawa-light.webp?v=20261206-v110-1',
    alt: 'nyairo 桌面端：汤川山间温泉小镇街区总图与翠泽汤屋详情',
    desc: '山间温泉小镇「汤川」含 15 处山坡地点与露天翠泽汤屋，出门沿登山道步行真实耗时，桌面端可随时热切换体验不同地貌。'
  },
  inobe: {
    label: '穗村 · 田园乡野',
    title: '街区与房间 · 穗村',
    dark: 'assets/screenshots/desktop-world-inobe-dark.webp?v=20261206-v110-1',
    light: 'assets/screenshots/desktop-world-inobe-light.webp?v=20261206-v110-1',
    alt: 'nyairo 桌面端：穗村田园乡野小镇街区总图与水车公园路线',
    desc: '田园农庄村落「穗村」含 14 处水渠、农田与水车公园节点，每段田埂步程均按路网距离真实计时。'
  },
  wakaba: {
    label: '栞泽 · 日常街区',
    title: '街区与房间 · 栞泽',
    dark: 'assets/screenshots/desktop-world-wakaba-dark.webp?v=20261206-v110-1',
    light: 'assets/screenshots/desktop-world-wakaba-light.webp?v=20261206-v110-1',
    alt: 'nyairo 桌面端：栞泽日常街区总图与栞泽书店陈设',
    desc: '日常居住街区「栞泽」含 16 处近郊商店街、向阳咖啡店与栞泽书店，桌面端支持一键切换或导入编辑器按心意改建。'
  }
};

const STAGE_SCENES_META = [
  {
    title: '实机演示',
    kind: 'video',
    dark: 'assets/screenshots/desktop-demo-dark.mp4?v=20261206-v110-1',
    light: 'assets/screenshots/desktop-demo-light.mp4?v=20261206-v110-1',
    stillDark: 'assets/screenshots/desktop-overview-dark.webp?v=20261206-v110-1',
    stillLight: 'assets/screenshots/desktop-overview-light.webp?v=20261206-v110-1'
  },
  { title: '状态总览', dark: 'assets/screenshots/desktop-overview-dark.webp?v=20261206-v110-1', light: 'assets/screenshots/desktop-overview-light.webp?v=20261206-v110-1' },
  { title: '街区与房间', dark: 'assets/screenshots/desktop-world-dark.webp?v=20261206-v110-1', light: 'assets/screenshots/desktop-world-light.webp?v=20261206-v110-1' },
  { title: '流式交谈', dark: 'assets/screenshots/desktop-talk-dark.webp?v=20261206-v110-1', light: 'assets/screenshots/desktop-talk-light.webp?v=20261206-v110-1' },
  { title: '文稿与共读', dark: 'assets/screenshots/desktop-notes-dark.webp?v=20261206-v110-1', light: 'assets/screenshots/desktop-notes-light.webp?v=20261206-v110-1' },
  { title: '地图编辑', dark: 'assets/screenshots/desktop-editor-dark.webp?v=20261206-v110-1', light: 'assets/screenshots/desktop-editor-light.webp?v=20261206-v110-1' }
];

const layoutSyncFns = [];
let syncHeaderLampFn = null;
let openStageLightboxFn = null;
let syncStageVideosFn = null;
let jumpStageSceneWorldFn = null;
let openSearchModalFn = null;
let closeSearchModalFn = null;
let closeStageLightboxFn = null;
let pendingSearchOpen = false;

function syncPageScrollLock(forceUnlock = false) {
  const searchEl = document.getElementById('search-modal');
  const lightboxEl = document.getElementById('stage-lightbox');
  const shouldLock = !forceUnlock && Boolean(
    (searchEl && searchEl.classList.contains('show') && !searchEl.classList.contains('is-closing')) ||
    (lightboxEl && lightboxEl.classList.contains('show') && !lightboxEl.classList.contains('is-closing'))
  );
  if (shouldLock) {
    if (document.documentElement.dataset.nyScrollLocked !== '1') {
      const sbw = Math.max(0, window.innerWidth - document.documentElement.clientWidth);
      document.documentElement.dataset.nyScrollLocked = '1';
      document.documentElement.style.overflowY = 'hidden';
      document.body.style.overflow = 'hidden';
      document.body.style.paddingRight = sbw > 0 ? `${sbw}px` : '';
    }
  } else if (document.documentElement.dataset.nyScrollLocked === '1') {
    delete document.documentElement.dataset.nyScrollLocked;
    document.documentElement.style.overflowY = '';
    document.body.style.overflow = '';
    document.body.style.paddingRight = '';
  }
}

function bootstrap() {
  initTheme();
  initLangDropdown();
  initPaletteDropdown();
  initHeaderPhysics();
  initSegmentedControls();
  initInstallDock();
  initProductStage();
  initStageLightbox();
  initTryoutSandbox();
  initGalleryActions();
  initEvolutionTimeline();
  initFaqAccordion();
  initScrollStage3D();
  initScrollReveal();
  initBentoMapInteraction();
  initContrastShowcase();
  renderSidebar();
  initHomeSectionLinks();
  initRouting();
  initCommandPalette();
  initMobileMenu();
  initBackToTop();
  initWeeklyReleaseCountdown();
}

const PALETTE_ORDER = [
  'deep-sea-sakura',
  'forest-mint',
  'burgundy-rosewood',
  'iris-lilac',
  'glacier-porcelain',
  'berry-peach'
];

const PALETTE_META = {
  'deep-sea-sakura': { light: '#f5efea', dark: '#0c0b0d', dayInk: '#122e8a', nightInk: '#f4c2d1', short: '深海', title: '深海 · 淡樱', index: '01 / 06' },
  'forest-mint': { light: '#f4f1ea', dark: '#0a0e0d', dayInk: '#164638', nightInk: '#a9dec6', short: '森林', title: '森林 · 薄荷', index: '02 / 06' },
  'burgundy-rosewood': { light: '#f7f1ee', dark: '#0d0a0c', dayInk: '#73142c', nightInk: '#e6b3bd', short: '酒红', title: '酒红 · 玫瑰', index: '03 / 06' },
  'iris-lilac': { light: '#f5f2f8', dark: '#0b0a10', dayInk: '#3e277a', nightInk: '#d5c3f8', short: '鸢尾', title: '鸢尾 · 丁香', index: '04 / 06' },
  'glacier-porcelain': { light: '#f2f5f9', dark: '#0a0c10', dayInk: '#164b8a', nightInk: '#b6d8f8', short: '霁青', title: '霁青 · 冰蓝', index: '05 / 06' },
  'berry-peach': { light: '#faf4f5', dark: '#0e0b0c', dayInk: '#8f2d4b', nightInk: '#f8cad6', short: '莓绯', title: '莓绯 · 蜜桃', index: '06 / 06' }
};

let paletteVtSeq = 0;
let activePaletteAnim = null;
let themeVtSeq = 0;
let activeThemeVt = null;
let paletteFeedbackTimers = { shuffle: null, star: null, sheen: null };

function getActivePalette() {
  const cur = document.documentElement.getAttribute('data-palette');
  return cur && PALETTE_META[cur] ? cur : 'deep-sea-sakura';
}

function syncMetaThemeColor() {
  const metaTheme = document.getElementById('meta-theme-color');
  if (!metaTheme) return;
  const theme = document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
  const pal = getActivePalette();
  metaTheme.setAttribute('content', PALETTE_META[pal][theme]);
}

function ensurePaletteWashBeam() {
  let beam = document.getElementById('palette-wash-beam');
  if (!beam && document.body) {
    beam = document.createElement('div');
    beam.id = 'palette-wash-beam';
    beam.className = 'palette-wash-beam';
    beam.setAttribute('aria-hidden', 'true');
    document.body.appendChild(beam);
  }
  return beam;
}

function renderPaletteDeckMeta(paletteId) {
  const meta = PALETTE_META[paletteId] || PALETTE_META['deep-sea-sakura'];
  const titleEl = document.getElementById('palette-stage-title');
  const hexEl = document.getElementById('palette-stage-hex');
  const counterEl = document.getElementById('palette-counter');
  if (titleEl) titleEl.textContent = meta.title;
  if (hexEl) hexEl.textContent = `${meta.dayInk} · ${meta.nightInk}`;
  if (counterEl) counterEl.textContent = meta.index;
}

function triggerPaletteFeedback(sourceCard) {
  const btn = document.getElementById('palette-btn');
  const star = document.getElementById('palette-stage-star');
  if (btn) {
    btn.classList.remove('is-shuffling');
    void btn.offsetWidth;
    btn.classList.add('is-shuffling');
    clearTimeout(paletteFeedbackTimers.shuffle);
    paletteFeedbackTimers.shuffle = setTimeout(() => btn.classList.remove('is-shuffling'), 480);
  }
  if (star) {
    star.classList.remove('is-popping');
    void star.offsetWidth;
    star.classList.add('is-popping');
    clearTimeout(paletteFeedbackTimers.star);
    paletteFeedbackTimers.star = setTimeout(() => star.classList.remove('is-popping'), 380);
  }
  const cardEl = sourceCard || document.querySelector('#palette-menu .palette-card.is-active');
  if (cardEl) {
    cardEl.classList.remove('is-sheen');
    void cardEl.offsetWidth;
    cardEl.classList.add('is-sheen');
    clearTimeout(paletteFeedbackTimers.sheen);
    paletteFeedbackTimers.sheen = setTimeout(() => cardEl.classList.remove('is-sheen'), 540);
  }
}

function applyPalette(paletteId) {
  const next = paletteId && PALETTE_META[paletteId] ? paletteId : 'deep-sea-sakura';
  if (next === 'deep-sea-sakura') {
    document.documentElement.removeAttribute('data-palette');
  } else {
    document.documentElement.setAttribute('data-palette', next);
  }
  try {
    localStorage.setItem('nyairo-palette', next);
  } catch {}
  syncMetaThemeColor();

  const capLabel = document.getElementById('palette-cap-label');
  if (capLabel) capLabel.textContent = PALETTE_META[next].short;

  const menu = document.getElementById('palette-menu');
  if (menu) {
    menu.querySelectorAll('.palette-card').forEach(card => {
      const active = card.getAttribute('data-palette-id') === next;
      card.classList.toggle('is-active', active);
      card.setAttribute('aria-checked', active ? 'true' : 'false');
    });
  }
  renderPaletteDeckMeta(next);
}

function switchPalette(paletteId, sourceCard = null) {
  const next = paletteId && PALETTE_META[paletteId] ? paletteId : 'deep-sea-sakura';
  if (next === getActivePalette()) return;

  const seq = ++paletteVtSeq;
  if (activePaletteAnim) {
    try { activePaletteAnim.cancel(); } catch {}
    activePaletteAnim = null;
  }
  if (activeThemeVt) {
    ++themeVtSeq;
    try { activeThemeVt.skipTransition(); } catch {}
    activeThemeVt = null;
    document.documentElement.classList.remove('vt-switching');
  }

  triggerPaletteFeedback(sourceCard);
  applyPalette(next);

  if (isReducedMotion()) return;

  const theme = document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
  const beamPrimary = theme === 'light' ? PALETTE_META[next].dayInk : PALETTE_META[next].nightInk;
  const beamSecondary = theme === 'light' ? PALETTE_META[next].nightInk : PALETTE_META[next].dayInk;
  const beam = ensurePaletteWashBeam();
  if (beam && typeof beam.animate === 'function') {
    beam.style.setProperty('--beam-primary', beamPrimary);
    beam.style.setProperty('--beam-secondary', beamSecondary);
    beam.style.opacity = '1';
    const anim = beam.animate(
      [
        { transform: 'translate3d(64vw, 0, 0)', opacity: 0 },
        { transform: 'translate3d(18vw, 0, 0)', opacity: 0.94, offset: 0.3 },
        { transform: 'translate3d(-68vw, 0, 0)', opacity: 0 }
      ],
      { duration: 580, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' }
    );
    activePaletteAnim = anim;
    Promise.resolve(anim.finished).catch(() => {}).finally(() => {
      if (seq === paletteVtSeq) {
        beam.style.opacity = '0';
        activePaletteAnim = null;
      }
    });
  }
}

function initPaletteDropdown() {
  const wrap = document.getElementById('palette-dropdown');
  const capsule = document.getElementById('palette-capsule');
  const btn = document.getElementById('palette-btn');
  const menu = document.getElementById('palette-menu');
  let savedPal = 'deep-sea-sakura';
  try {
    savedPal = localStorage.getItem('nyairo-palette') || 'deep-sea-sakura';
  } catch {}
  applyPalette(savedPal);
  if (!wrap || !btn || !menu) return;

  const isOpen = () => menu.classList.contains('is-open');
  const clampPaletteMenu = () => {
    const wrapRect = wrap.getBoundingClientRect();
    const menuWidth = menu.offsetWidth || Math.min(372, window.innerWidth - 24);
    const pad = 12;
    const idealRight = wrapRect.right;
    const idealLeft = idealRight - menuWidth;
    let shiftX = 0;
    if (idealLeft < pad) {
      shiftX = pad - idealLeft;
    } else if (idealRight > window.innerWidth - pad) {
      shiftX = (window.innerWidth - pad) - idealRight;
    }
    menu.style.setProperty('--menu-shift-x', `${Math.round(shiftX)}px`);
  };
  const openMenu = () => {
    clampPaletteMenu();
    renderPaletteDeckMeta(getActivePalette());
    menu.classList.add('is-open');
    if (capsule) capsule.classList.add('is-open');
    menu.setAttribute('aria-hidden', 'false');
    btn.setAttribute('aria-expanded', 'true');
  };
  const closeMenu = () => {
    if (!isOpen()) return;
    menu.classList.remove('is-open');
    if (capsule) capsule.classList.remove('is-open');
    menu.setAttribute('aria-hidden', 'true');
    btn.setAttribute('aria-expanded', 'false');
    renderPaletteDeckMeta(getActivePalette());
  };

  btn.addEventListener('click', e => {
    e.stopPropagation();
    const langMenu = document.getElementById('lang-menu');
    const langBtn = document.getElementById('lang-btn');
    if (langMenu && !langMenu.hidden) {
      langMenu.hidden = true;
      if (langBtn) langBtn.setAttribute('aria-expanded', 'false');
    }
    if (isOpen()) {
      closeMenu();
    } else {
      openMenu();
    }
  });

  menu.addEventListener('click', e => {
    const card = e.target.closest('[data-palette-id]');
    if (card) {
      e.stopPropagation();
      switchPalette(card.getAttribute('data-palette-id'), card);
      return;
    }
    const modeBtn = e.target.closest('[data-theme-pick]');
    if (modeBtn) {
      e.stopPropagation();
      const pick = modeBtn.getAttribute('data-theme-pick');
      const curTheme = document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
      if (pick !== curTheme) {
        switchTheme(pick, e);
      }
      return;
    }
    const shuffleBtn = e.target.closest('#palette-shuffle');
    if (shuffleBtn) {
      e.stopPropagation();
      shuffleBtn.classList.remove('is-spinning');
      void shuffleBtn.offsetWidth;
      shuffleBtn.classList.add('is-spinning');
      setTimeout(() => shuffleBtn.classList.remove('is-spinning'), 440);
      const cur = getActivePalette();
      const candidates = PALETTE_ORDER.filter(id => id !== cur);
      const next = candidates[Math.floor(Math.random() * candidates.length)];
      const nextCard = menu.querySelector(`[data-palette-id="${next}"]`);
      switchPalette(next, nextCard);
    }
  });

  const grid = menu.querySelector('.palette-tray-grid');
  if (grid) {
    grid.querySelectorAll('.palette-card').forEach(card => {
      const palId = card.getAttribute('data-palette-id');
      card.addEventListener('mouseenter', () => renderPaletteDeckMeta(palId));
      card.addEventListener('focus', () => renderPaletteDeckMeta(palId));
      card.addEventListener('blur', () => renderPaletteDeckMeta(getActivePalette()));
    });
    grid.addEventListener('mouseleave', () => renderPaletteDeckMeta(getActivePalette()));
  }

  window.addEventListener('resize', () => {
    if (isOpen()) clampPaletteMenu();
  }, { passive: true });

  document.addEventListener('click', e => {
    if (e.target === document.documentElement && document.documentElement.classList.contains('vt-palette')) return;
    if (!wrap.contains(e.target)) closeMenu();
  });

  window.addEventListener('keydown', e => {
    if (e.key === 'Escape' && isOpen()) {
      closeMenu();
      btn.focus();
    }
  });
}

function initLangDropdown() {
  const wrap = document.getElementById('lang-dropdown');
  const btn = document.getElementById('lang-btn');
  const menu = document.getElementById('lang-menu');
  if (!wrap || !btn || !menu) return;

  const closeMenu = () => {
    if (menu.hidden) return;
    menu.hidden = true;
    btn.setAttribute('aria-expanded', 'false');
  };

  btn.addEventListener('click', e => {
    e.stopPropagation();
    const palMenu = document.getElementById('palette-menu');
    const palCap = document.getElementById('palette-capsule');
    const palBtn = document.getElementById('palette-btn');
    if (palMenu && palMenu.classList.contains('is-open')) {
      palMenu.classList.remove('is-open');
      if (palCap) palCap.classList.remove('is-open');
      palMenu.setAttribute('aria-hidden', 'true');
      if (palBtn) palBtn.setAttribute('aria-expanded', 'false');
    }
    const nextOpen = menu.hidden;
    menu.hidden = !nextOpen;
    btn.setAttribute('aria-expanded', String(nextOpen));
  });

  document.addEventListener('click', e => {
    if (e.target === document.documentElement && document.documentElement.classList.contains('vt-palette')) return;
    if (!wrap.contains(e.target)) closeMenu();
  });

  window.addEventListener('keydown', e => {
    if (e.key === 'Escape' && !menu.hidden) {
      closeMenu();
      btn.focus();
    }
  });
}

/* ==========================================================================
   1. Theme Switcher with Smooth Cross-Dissolve View Transition
   ========================================================================== */
function initTheme() {
  const themeBtn = document.getElementById('theme-toggle');
  let saved = 'light';
  try {
    saved = localStorage.getItem('nyairo-theme') || localStorage.getItem('chiyo-theme') || 'light';
  } catch {}
  applyTheme(saved, false);
  requestAnimationFrame(() => {
    requestAnimationFrame(() => {
      document.documentElement.classList.add('theme-ready');
    });
  });

  if (themeBtn) {
    themeBtn.addEventListener('click', e => {
      const cur = document.documentElement.getAttribute('data-theme') || 'light';
      switchTheme(cur === 'dark' ? 'light' : 'dark', e);
    });
  }
}

function switchTheme(nextTheme, sourceEvent) {
  const seq = ++themeVtSeq;
  if (activePaletteAnim) {
    ++paletteVtSeq;
    try { activePaletteAnim.cancel(); } catch {}
    activePaletteAnim = null;
    const beam = document.getElementById('palette-wash-beam');
    if (beam) beam.style.opacity = '0';
  }
  if (activeThemeVt) {
    try { activeThemeVt.skipTransition(); } catch {}
    activeThemeVt = null;
  }

  const toggleEl = document.getElementById('theme-toggle');
  const reduced = isReducedMotion();
  if (toggleEl && !reduced) {
    toggleEl.classList.remove('is-popping-theme');
    void toggleEl.offsetWidth;
    toggleEl.classList.add('is-popping-theme');
    clearTimeout(toggleEl._popTimer);
    toggleEl._popTimer = setTimeout(() => toggleEl.classList.remove('is-popping-theme'), 360);
  }

  if (!document.startViewTransition || reduced) {
    applyTheme(nextTheme);
    return;
  }

  let cx = 0;
  let cy = 0;
  if (sourceEvent && typeof sourceEvent.clientX === 'number' && (sourceEvent.clientX > 0 || sourceEvent.clientY > 0)) {
    cx = Math.round(sourceEvent.clientX);
    cy = Math.round(sourceEvent.clientY);
  } else if (toggleEl && typeof toggleEl.getBoundingClientRect === 'function') {
    const r = toggleEl.getBoundingClientRect();
    if (r.width > 0 || r.height > 0) {
      cx = Math.round(r.left + r.width / 2);
      cy = Math.round(r.top + r.height / 2);
    }
  }
  if (!cx && !cy) {
    cx = Math.max(0, (window.innerWidth || 1280) - 48);
    cy = 30;
  }
  const endR = Math.ceil(Math.hypot(Math.max(cx, (window.innerWidth || 1280) - cx), Math.max(cy, (window.innerHeight || 800) - cy)));

  document.documentElement.classList.add('vt-switching');
  const transition = document.startViewTransition(() => {
    applyTheme(nextTheme);
  });
  activeThemeVt = transition;

  transition.ready.then(() => {
    if (seq !== themeVtSeq) return;
    document.documentElement.animate(
      { clipPath: [`circle(0px at ${cx}px ${cy}px)`, `circle(${endR}px at ${cx}px ${cy}px)`] },
      { duration: 420, easing: 'cubic-bezier(0.22, 1, 0.36, 1)', fill: 'both', pseudoElement: '::view-transition-new(root)' }
    );
  }).catch(() => {});

  Promise.resolve(transition.finished).finally(() => {
    if (seq !== themeVtSeq) return;
    activeThemeVt = null;
    document.documentElement.classList.remove('vt-switching');
  });
}

function applyTheme(theme, persist = true) {
  const next = theme === 'dark' ? 'dark' : 'light';
  document.documentElement.setAttribute('data-theme', next);
  syncMetaThemeColor();
  if (persist) {
    try {
      localStorage.setItem('nyairo-theme', next);
      localStorage.setItem('chiyo-theme', next);
    } catch {}
  }
  if (typeof syncStageVideosFn === 'function') syncStageVideosFn();
  const backdrop = document.getElementById('stage-lightbox');
  if (backdrop && backdrop.classList.contains('show')) {
    backdrop.dispatchEvent(new Event('nyairo-theme-sync'));
  }

  const btnEl = document.getElementById('theme-toggle');
  if (btnEl) {
    btnEl.setAttribute('aria-pressed', next === 'light' ? 'true' : 'false');
    btnEl.setAttribute('title', next === 'dark' ? '切换为亮色模式' : '切换为暗色模式');
  }

  document.querySelectorAll('#palette-menu [data-theme-pick]').forEach(modeBtn => {
    const active = modeBtn.getAttribute('data-theme-pick') === next;
    modeBtn.classList.toggle('is-active', active);
    modeBtn.setAttribute('aria-pressed', active ? 'true' : 'false');
  });
}

/* ==========================================================================
   2. Header Dual-Layer Nav Physics + Scroll Progress + Home Scrollspy
   ========================================================================== */
function initHeaderPhysics() {
  const nav = document.getElementById('header-nav');
  const hoverPill = document.getElementById('nav-hover-pill');
  const activeLamp = document.getElementById('nav-active-lamp');
  const progressBar = document.getElementById('scroll-progress-bar');
  if (!nav) return;

  const links = Array.from(nav.querySelectorAll('.nav-link'));

  function syncActiveLamp() {
    if (!activeLamp) return;
    const active = nav.querySelector('.nav-link.active');
    if (!active || active.offsetWidth === 0) {
      activeLamp.style.opacity = '0';
      return;
    }
    const pad = 11;
    const x = active.offsetLeft + pad;
    const w = Math.max(12, active.offsetWidth - pad * 2);
    activeLamp.style.opacity = '1';
    activeLamp.style.width = `${w}px`;
    activeLamp.style.transform = `translate3d(${x}px, 0, 0)`;
  }

  syncHeaderLampFn = syncActiveLamp;
  layoutSyncFns.push(syncActiveLamp);
  requestAnimationFrame(syncActiveLamp);

  links.forEach(link => {
    link.addEventListener('mouseenter', () => {
      if (!hoverPill || link.offsetWidth === 0) return;
      hoverPill.style.width = `${link.offsetWidth}px`;
      hoverPill.style.transform = `translate3d(${link.offsetLeft}px, 0, 0)`;
      hoverPill.style.opacity = '1';
    });
  });

  nav.addEventListener('mouseleave', () => {
    if (hoverPill) hoverPill.style.opacity = '0';
  });

  // Scroll Progress + Header Elevation + Homepage Section Scrollspy + Back-to-Top visibility
  const headerEl = document.querySelector('.site-header');
  const backTopBtn = document.getElementById('back-to-top');
  let ticking = false;
  function onScrollFrame() {
    ticking = false;
    const docEl = document.documentElement;
    const maxScroll = docEl.scrollHeight - window.innerHeight;
    if (headerEl) {
      headerEl.classList.toggle('is-scrolled', window.scrollY > 12);
    }
    if (progressBar) {
      if (maxScroll > 120 && window.scrollY > 24) {
        const ratio = Math.min(1, Math.max(0, window.scrollY / maxScroll));
        progressBar.classList.add('is-visible');
        progressBar.style.transform = `scaleX(${ratio.toFixed(4)})`;
      } else {
        progressBar.classList.remove('is-visible');
      }
    }
    if (backTopBtn) {
      backTopBtn.classList.toggle('is-visible', window.scrollY > 680);
    }

    const homeView = document.getElementById('view-home');
    if (homeView && homeView.style.display !== 'none') {
      const faqEl = document.getElementById('home-faq');
      const galEl = document.getElementById('home-gallery');
      const capEl = document.getElementById('home-capabilities');
      const archEl = document.getElementById('home-arch');
      const tryEl = document.getElementById('home-tryout');
      const prevEl = document.getElementById('home-preview');
      let activeId = 'nav-home';
      if (faqEl && faqEl.getBoundingClientRect().top <= 240) {
        activeId = 'nav-faq';
      } else if (galEl && galEl.getBoundingClientRect().top <= 240) {
        activeId = 'nav-gallery';
      } else if (capEl && capEl.getBoundingClientRect().top <= 240) {
        activeId = 'nav-capabilities';
      } else if (archEl && archEl.getBoundingClientRect().top <= 240) {
        activeId = 'nav-arch';
      } else if (tryEl && tryEl.getBoundingClientRect().top <= 240) {
        activeId = 'nav-tryout';
      } else if (prevEl && prevEl.getBoundingClientRect().top <= 240) {
        activeId = 'nav-preview';
      }
      const curActive = nav.querySelector('.nav-link.active');
      if (!curActive || curActive.id !== activeId) {
        links.forEach(l => l.classList.toggle('active', l.id === activeId));
        syncActiveLamp();
      }
    }
  }

  window.addEventListener('scroll', () => {
    if (!ticking) {
      ticking = true;
      requestAnimationFrame(onScrollFrame);
    }
  }, { passive: true });
}

/* ==========================================================================
   3. Spring Sliding Segmented Controls & Smooth Height Morphing
   ========================================================================== */
function syncSegThumb(bar) {
  if (!bar) return;
  const thumb = bar.querySelector('.seg-thumb');
  const active = bar.querySelector('.seg-btn.is-active');
  if (!thumb || !active) return;
  const w = active.offsetWidth;
  const x = active.offsetLeft;
  if (w > 0) {
    const first = !thumb.dataset.segInit;
    if (first) thumb.style.transition = 'none';
    thumb.style.width = `${w}px`;
    thumb.style.transform = `translate3d(${x}px, 0, 0)`;
    if (first) {
      void thumb.offsetWidth;
      thumb.style.transition = '';
      thumb.dataset.segInit = '1';
    }
  }
}

function initSegmentedControls() {
  document.querySelectorAll('.seg-bar').forEach(bar => {
    const update = () => syncSegThumb(bar);
    layoutSyncFns.push(update);
    requestAnimationFrame(update);
    if (typeof ResizeObserver !== 'undefined') {
      const ro = new ResizeObserver(update);
      ro.observe(bar);
    }
  });
  window.addEventListener('resize', () => layoutSyncFns.forEach(fn => fn()));
}

function morphContainerHeight(viewport, mutateDom) {
  if (!viewport || isReducedMotion()) {
    mutateDom();
    return;
  }
  if (typeof viewport._morphCleanup === 'function') {
    viewport._morphCleanup();
  }
  const startH = viewport.offsetHeight;
  viewport.style.height = `${startH}px`;
  mutateDom();
  // Measure target height cleanly
  viewport.style.height = 'auto';
  const endH = viewport.offsetHeight;
  if (Math.abs(endH - startH) < 2) {
    viewport.style.height = '';
    return;
  }
  viewport.style.height = `${startH}px`;
  void viewport.offsetHeight;
  viewport.style.height = `${endH}px`;

  const done = e => {
    if (e && (e.target !== viewport || e.propertyName !== 'height')) return;
    viewport.style.height = '';
    viewport.removeEventListener('transitionend', done);
    viewport._morphCleanup = null;
  };
  viewport._morphCleanup = () => {
    viewport.removeEventListener('transitionend', done);
    viewport.style.height = '';
    viewport._morphCleanup = null;
  };
  viewport.addEventListener('transitionend', done);
}

/* ==========================================================================
   4. Download Guidance, SHA256 / CLI Copy & Agent Prompt Drawer
   ========================================================================== */
function initInstallDock() {
  // Post-download gentle guidance for Windows setup.exe (Hero + #home-downloads card)
  [
    ['win-download-btn', 'win-dl-feedback'],
    ['dl-win-card-btn', 'dl-win-card-feedback']
  ].forEach(([btnId, fbId]) => {
    const btn = document.getElementById(btnId);
    const fb = document.getElementById(fbId);
    if (!btn || !fb) return;
    btn.addEventListener('click', () => {
      if (!fb.hidden) return;
      fb.hidden = false;
    });
  });

  // Copy setup.exe SHA256 (download card + trust verify bar)
  [
    ['copy-setup-sha', 'sha-copy-label'],
    ['copy-trust-sha', 'trust-sha-label']
  ].forEach(([btnId, lblId]) => {
    const shaBtn = document.getElementById(btnId);
    const shaLbl = document.getElementById(lblId);
    if (!shaBtn || !shaLbl) return;
    shaBtn.addEventListener('click', async () => {
      const sha = shaBtn.getAttribute('data-sha') || '';
      const ok = await writeClipboardText(sha);
      shaLbl.textContent = ok ? '已复制 ✓' : '复制失败';
      setTimeout(() => { shaLbl.textContent = '复制'; }, 2000);
    });
  });

  // Copy CLI install command (works on both the code bar and its action button)
  const cmdBar = document.getElementById('hero-cmd');
  const cmdBtn = document.getElementById('hero-cmd-btn');
  if (cmdBar && cmdBtn) {
    const defaultLabel = cmdBtn.textContent || '复制命令';
    const triggerCliCopy = async () => {
      const codeEl = cmdBar.querySelector('.cmd-code');
      if (!codeEl) return;
      const ok = await copyElementText(codeEl);
      cmdBtn.textContent = ok ? '已复制 ✓' : '请按 Ctrl+C';
      cmdBtn.classList.toggle('copied', ok);
      setTimeout(() => {
        cmdBtn.textContent = defaultLabel;
        cmdBtn.classList.remove('copied');
      }, 2000);
    };
    cmdBar.addEventListener('click', e => {
      if (e.target === cmdBtn) return;
      triggerCliCopy();
    });
    cmdBar.addEventListener('keydown', e => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        triggerCliCopy();
      }
    });
    cmdBtn.addEventListener('click', e => {
      e.stopPropagation();
      triggerCliCopy();
    });
  }

  // Agent Prompt Drawer (Smooth Height Animation) & Copy
  const drawerBtn = document.getElementById('agent-toggle-drawer');
  const drawerPre = document.getElementById('agent-code-drawer');
  const drawerLbl = document.getElementById('drawer-toggle-label');
  if (drawerBtn && drawerPre) {
    let drawerAnim = null;
    drawerBtn.addEventListener('click', () => {
      const nextOpen = drawerPre.hidden;
      drawerBtn.setAttribute('aria-expanded', String(nextOpen));
      if (drawerLbl) {
        drawerLbl.textContent = nextOpen ? '收起指令全文' : '展开查看指令全文';
      }
      if (drawerAnim) {
        drawerAnim.cancel();
        drawerAnim = null;
      }
      if (isReducedMotion() || typeof drawerPre.animate !== 'function') {
        drawerPre.style.overflow = '';
        drawerPre.hidden = !nextOpen;
        return;
      }
      if (nextOpen) {
        drawerPre.hidden = false;
        const targetH = drawerPre.offsetHeight;
        drawerPre.style.overflow = 'hidden';
        drawerAnim = drawerPre.animate(
          [
            { height: '0px', opacity: 0, marginTop: '0px' },
            { height: `${targetH}px`, opacity: 1, marginTop: '16px' }
          ],
          { duration: 280, easing: 'cubic-bezier(0.16, 1, 0.3, 1)' }
        );
        drawerAnim.onfinish = () => {
          drawerPre.style.overflow = '';
          drawerAnim = null;
        };
        drawerAnim.oncancel = () => {
          drawerPre.style.overflow = '';
        };
      } else {
        const startH = drawerPre.offsetHeight;
        drawerPre.style.overflow = 'hidden';
        drawerAnim = drawerPre.animate(
          [
            { height: `${startH}px`, opacity: 1, marginTop: '16px' },
            { height: '0px', opacity: 0, marginTop: '0px' }
          ],
          { duration: 220, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' }
        );
        drawerAnim.onfinish = () => {
          drawerPre.hidden = true;
          drawerPre.style.overflow = '';
          drawerAnim = null;
        };
        drawerAnim.oncancel = () => {
          drawerPre.style.overflow = '';
        };
      }
    });
  }

  const agentBtn = document.getElementById('agent-cmd-btn');
  const agentCode = document.getElementById('agent-prompt-code');
  if (agentBtn && agentCode) {
    agentBtn.addEventListener('click', async () => {
      const ok = await writeClipboardText(agentCode.textContent || '');
      const span = agentBtn.querySelector('span');
      if (span) {
        const prev = span.textContent;
        span.textContent = ok ? '已复制完整 Prompt ✓' : '复制失败，请展开手动复制';
        setTimeout(() => { span.textContent = prev; }, 2400);
      }
    });
  }
}

/* ==========================================================================
   5. Interactive Real Desktop Stage (Auto-Cycle + Directional Slide + Cascade)
   ========================================================================== */
function initProductStage() {
  const stageEl = document.getElementById('app-stage');
  const bar = document.getElementById('stage-seg');
  const autoBar = document.getElementById('stage-auto-bar');
  const zoomBtn = document.getElementById('stage-zoom-btn');
  const screenWrap = document.getElementById('stage-screen-wrap');
  const pausePill = document.getElementById('stage-pause-pill');
  if (!bar || !stageEl) return;

  const btns = Array.from(bar.querySelectorAll('.seg-btn'));
  const scenes = Array.from(document.querySelectorAll('.stage-scene'));
  const captionCells = Array.from(document.querySelectorAll('.stage-caption-cell'));
  const worldStrip = document.getElementById('stage-world-strip');

  const darkV = document.getElementById('stage-video-dark');
  const lightV = document.getElementById('stage-video-light');

  let currentIdx = 0;
  let manualLocked = false;

  function syncStageVideos(restartFromZero = false) {
    if (!darkV && !lightV) return;
    const theme = document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
    const activeV = theme === 'light' ? lightV : darkV;
    const idleV = theme === 'light' ? darkV : lightV;
    const prevTime = idleV && Number.isFinite(idleV.currentTime) ? idleV.currentTime : 0;
    if (idleV && !idleV.paused) idleV.pause();

    const lbOpen = !!document.getElementById('stage-lightbox')?.classList.contains('show');
    const homeHidden = document.getElementById('view-home')?.style.display === 'none';
    const collagePending = document.body.classList.contains('ny-variant-topright') && !document.getElementById('ny-collage-track');
    const shouldPlay = !collagePending && currentIdx === 0 && !stageEl.classList.contains('is-out-of-view') && !lbOpen && !homeHidden && !document.hidden;

    if (activeV) {
      if (shouldPlay && activeV.preload !== 'auto') {
        activeV.preload = 'auto';
      }
      if (restartFromZero || activeV.ended) {
        try { activeV.currentTime = 0; } catch {}
      } else if (prevTime > 0 && activeV.currentTime < 0.05 && Number.isFinite(activeV.duration) && activeV.duration > prevTime) {
        try { activeV.currentTime = prevTime; } catch {}
      }
      if (shouldPlay) {
        const p = activeV.play();
        if (p && typeof p.catch === 'function') p.catch(() => {});
      } else if (!activeV.paused) {
        activeV.pause();
      }
    }
  }
  [darkV, lightV].forEach(v => {
    if (!v) return;
    v.addEventListener('ended', () => {
      try { v.currentTime = 0; } catch {}
      syncStageVideos();
    });
  });
  document.addEventListener('visibilitychange', () => syncStageVideos());
  syncStageVideosFn = () => {
    syncStageVideos();
    const lbBackdrop = document.getElementById('stage-lightbox');
    if (lbBackdrop && lbBackdrop.classList.contains('show')) {
      lbBackdrop.dispatchEvent(new CustomEvent('nyairo-theme-sync'));
    }
  };

  function restartAutoProgress() {
    if (!autoBar || isReducedMotion() || manualLocked) {
      if (autoBar) autoBar.classList.remove('is-running');
      if (pausePill) pausePill.style.display = 'none';
      return;
    }
    autoBar.style.setProperty('--stage-dur', currentIdx === 0 ? '17s' : '6.5s');
    autoBar.classList.remove('is-running');
    void autoBar.offsetWidth;
    autoBar.classList.add('is-running');
  }

  function setScene(index, focus = false, byUser = false) {
    const prevIdx = currentIdx;
    const movingLeft = index < prevIdx;
    currentIdx = index;

    if (byUser === true) {
      manualLocked = true;
      if (autoBar) autoBar.classList.remove('is-running');
      if (pausePill) pausePill.style.display = 'none';
    }

    btns.forEach((b, i) => {
      const active = i === index;
      b.classList.toggle('is-active', active);
      b.setAttribute('aria-selected', String(active));
      b.tabIndex = active ? 0 : -1;
      if (active && focus) b.focus();
    });

    scenes.forEach((s, i) => {
      const active = i === index;
      if (active && i !== prevIdx) {
        s.classList.toggle('from-left', movingLeft);
        void s.offsetWidth;
      }
      s.classList.toggle('is-active', active);
      if (!active) {
        s.classList.toggle('from-left', i < index);
      }
    });

    const caps = STAGE_CAPTIONS[index];
    if (caps) {
      caps.forEach((c, idx) => {
        const n = idx + 1;
        const kEl = document.getElementById(`cap-kicker-${n}`);
        const tEl = document.getElementById(`cap-title-${n}`);
        const dEl = document.getElementById(`cap-desc-${n}`);
        if (kEl) kEl.textContent = c.kicker;
        if (tEl) tEl.textContent = c.title;
        if (dEl) dEl.textContent = c.desc;
      });
      if (prevIdx !== index && !isReducedMotion()) {
        captionCells.forEach(cell => {
          cell.classList.remove('is-refreshing');
          void cell.offsetWidth;
          cell.classList.add('is-refreshing');
        });
      }
    }

    syncSegThumb(bar);
    if (worldStrip) {
      const shell = worldStrip.closest ? worldStrip.closest('.ny-world-strip-shell') : null;
      if (shell) {
        worldStrip.hidden = false;
        shell.classList.toggle('is-open', index === 2);
        worldStrip.inert = index !== 2;
        worldStrip.setAttribute('aria-hidden', index === 2 ? 'false' : 'true');
      } else {
        worldStrip.hidden = index !== 2;
      }
      if (index === 2) {
        requestAnimationFrame(() => {
          const wb = document.getElementById('stage-world-bar');
          if (wb && typeof wb._syncThumb === 'function') wb._syncThumb();
        });
      }
    }
    restartAutoProgress();
    syncStageVideos(prevIdx !== 0 && index === 0);
  }

  if (autoBar) {
    autoBar.addEventListener('animationend', () => {
      if (manualLocked) return;
      const homeView = document.getElementById('view-home');
      if (homeView && homeView.style.display === 'none') return;
      setScene((currentIdx + 1) % btns.length, false, false);
    });
    requestAnimationFrame(restartAutoProgress);
  }

  // Pause auto-cycle & video when scrolled away from viewport (defer IntersectionObserver until after collage mounts)
  stageEl.classList.add('is-out-of-view');
  requestAnimationFrame(() => {
    const r = stageEl.getBoundingClientRect();
    const inView = r.top <= window.innerHeight + 380 && r.bottom >= -380;
    stageEl.classList.toggle('is-out-of-view', !inView);
    if (typeof IntersectionObserver !== 'undefined') {
      const stageIo = new IntersectionObserver(
        entries => {
          entries.forEach(entry => {
            stageEl.classList.toggle('is-out-of-view', !entry.isIntersecting);
          });
          syncStageVideos();
        },
        { threshold: 0.01, rootMargin: '380px 0px' }
      );
      stageIo.observe(stageEl);
    }
    syncStageVideos();
  });

  const triggerZoom = () => {
    manualLocked = true;
    if (autoBar) autoBar.classList.remove('is-running');
    if (pausePill) pausePill.style.display = 'none';
    syncStageVideos();
    if (typeof openStageLightboxFn === 'function') {
      openStageLightboxFn(currentIdx, idx => setScene(idx, false, true));
    }
  };

  if (zoomBtn) zoomBtn.addEventListener('click', triggerZoom);
  if (screenWrap) {
    screenWrap.addEventListener('click', triggerZoom);
    screenWrap.addEventListener('keydown', e => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        triggerZoom();
      }
    });
  }

  btns.forEach((btn, idx) => {
    btn.addEventListener('click', () => setScene(idx, false, true));
    btn.addEventListener('keydown', e => {
      let next;
      if (e.key === 'ArrowRight') next = (idx + 1) % btns.length;
      if (e.key === 'ArrowLeft') next = (idx - 1 + btns.length) % btns.length;
      if (e.key === 'Home') next = 0;
      if (e.key === 'End') next = btns.length - 1;
      if (next === undefined) return;
      e.preventDefault();
      setScene(next, true, true);
    });
  });

  // Scene 2 Multi-Town Screenshot Switcher (凪浦 / 汤川 / 穗村 / 栞泽)
  const worldBar = document.getElementById('stage-world-bar');
  const worldThumb = document.getElementById('world-pill-thumb');
  const worldImgDark = document.getElementById('stage-world-img-dark');
  const worldImgLight = document.getElementById('stage-world-img-light');
  if (worldBar && worldImgDark && worldImgLight) {
    const worldBtns = Array.from(worldBar.querySelectorAll('.stage-world-pill'));
    let activeWorldSlug = 'nagiura';

    const syncWorldThumb = () => {
      if (!worldThumb) return;
      const act = worldBar.querySelector('.stage-world-pill.is-active');
      if (!act || act.offsetWidth === 0) return;
      worldBar.classList.add('has-glider');
      worldThumb.style.width = `${act.offsetWidth}px`;
      worldThumb.style.transform = `translate3d(${act.offsetLeft}px, 0, 0)`;
    };
    worldBar._syncThumb = syncWorldThumb;
    layoutSyncFns.push(syncWorldThumb);

    const selectWorld = (slug, byUser = true) => {
      const preset = STAGE_WORLD_PRESETS[slug];
      if (!preset) return;
      const changed = slug !== activeWorldSlug;
      activeWorldSlug = slug;
      if (byUser) {
        manualLocked = true;
        if (autoBar) autoBar.classList.remove('is-running');
        if (pausePill) pausePill.style.display = 'none';
      }
      worldBtns.forEach(b => {
        const active = b.getAttribute('data-world') === slug;
        b.classList.toggle('is-active', active);
        b.setAttribute('aria-pressed', String(active));
      });
      syncWorldThumb();
      worldImgDark.src = preset.dark;
      worldImgLight.src = preset.light;
      worldImgDark.alt = preset.alt;
      worldImgLight.alt = preset.alt;
      if (changed && !isReducedMotion()) {
        [worldImgDark, worldImgLight].forEach(img => {
          img.classList.remove('is-switching-town');
          void img.offsetWidth;
          img.classList.add('is-switching-town');
        });
      }
      if (STAGE_SCENES_META[2]) {
        STAGE_SCENES_META[2].title = preset.title;
        STAGE_SCENES_META[2].dark = preset.dark;
        STAGE_SCENES_META[2].light = preset.light;
      }
      if (STAGE_CAPTIONS[2]?.[0]) {
        STAGE_CAPTIONS[2][0].desc = preset.desc;
        if (currentIdx === 2) {
          const dEl = document.getElementById('cap-desc-1');
          if (dEl) dEl.textContent = preset.desc;
        }
      }
    };

    worldBar.addEventListener('click', e => e.stopPropagation());
    worldBar.addEventListener('keydown', e => e.stopPropagation());
    worldBtns.forEach(btn => {
      btn.addEventListener('click', e => {
        e.stopPropagation();
        selectWorld(btn.getAttribute('data-world'), true);
      });
    });

    jumpStageSceneWorldFn = (sceneIdx, worldSlug = null) => {
      setScene(sceneIdx, false, true);
      if (worldSlug && sceneIdx === 2) {
        requestAnimationFrame(() => selectWorld(worldSlug, true));
      }
    };
  } else {
    jumpStageSceneWorldFn = sceneIdx => setScene(sceneIdx, false, true);
  }

  // Pre-decode remaining stage screenshots (and extra world stills) during idle time
  const warmStageImages = () => {
    stageEl.querySelectorAll('img[loading="lazy"]').forEach(img => {
      img.loading = 'eager';
      if (typeof img.decode === 'function') img.decode().catch(() => {});
    });
    Object.values(STAGE_WORLD_PRESETS).forEach(p => {
      ['dark', 'light'].forEach(k => {
        const pre = new Image();
        pre.src = p[k];
      });
    });
  };
  if (typeof requestIdleCallback === 'function') {
    requestIdleCallback(warmStageImages, { timeout: 1200 });
  } else {
    setTimeout(warmStageImages, 500);
  }
}

function initStageLightbox() {
  const backdrop = document.getElementById('stage-lightbox');
  const closeBtn = document.getElementById('lightbox-close');
  const prevBtn = document.getElementById('lightbox-prev');
  const nextBtn = document.getElementById('lightbox-next');
  const counterEl = document.getElementById('lightbox-counter');
  const titleEl = document.getElementById('lightbox-title');
  const imgDark = document.getElementById('lightbox-img-dark');
  const imgLight = document.getElementById('lightbox-img-light');
  const vidDark = document.getElementById('lightbox-video-dark');
  const vidLight = document.getElementById('lightbox-video-light');
  const tabsWrap = document.getElementById('lightbox-tabs');
  const lbThumb = tabsWrap ? tabsWrap.querySelector('.lb-seg-thumb') : null;
  const tabs = Array.from(document.querySelectorAll('#lightbox-tabs .lightbox-tab'));
  if (!backdrop || !imgDark || !imgLight) return;

  let activeIdx = 0;
  let onSceneSync = null;
  let closeTimer = null;
  let lastTrigger = null;

  function syncLbThumb() {
    if (!tabsWrap || !lbThumb) return;
    const act = tabsWrap.querySelector('.lightbox-tab.is-active');
    if (!act || act.offsetWidth === 0) return;
    tabsWrap.classList.add('has-glider');
    lbThumb.style.width = `${act.offsetWidth}px`;
    lbThumb.style.transform = `translate3d(${act.offsetLeft}px, 0, 0)`;
  }
  layoutSyncFns.push(syncLbThumb);

  function syncLightboxMedia(meta, animateSwitch = false) {
    const reduced = isReducedMotion();
    const isVideo = meta?.kind === 'video' && backdrop.classList.contains('show');
    const theme = document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
    if (isVideo && vidDark && vidLight) {
      imgDark.hidden = true;
      imgLight.hidden = true;
      vidDark.hidden = false;
      vidLight.hidden = false;
      const activeV = theme === 'light' ? vidLight : vidDark;
      const idleV = theme === 'light' ? vidDark : vidLight;
      if (idleV && !idleV.paused) idleV.pause();
      if (activeV.preload !== 'auto') activeV.preload = 'auto';
      if (activeV.ended) {
        try { activeV.currentTime = 0; } catch {}
      }
      activeV.play().catch(() => {});
    } else {
      if (vidDark) { if (!vidDark.paused) vidDark.pause(); vidDark.hidden = true; }
      if (vidLight) { if (!vidLight.paused) vidLight.pause(); vidLight.hidden = true; }
      imgDark.hidden = false;
      imgLight.hidden = false;
      imgDark.src = (reduced && meta.stillDark) ? meta.stillDark : (meta.stillDark || meta.dark);
      imgLight.src = (reduced && meta.stillLight) ? meta.stillLight : (meta.stillLight || meta.light);
      imgDark.alt = `nyairo 桌面端高清预览：${meta.title}`;
      imgLight.alt = `nyairo 桌面端高清预览：${meta.title}`;
      if (animateSwitch && !reduced) {
        [imgDark, imgLight].forEach(img => {
          img.classList.remove('is-switching');
          void img.offsetWidth;
          img.classList.add('is-switching');
        });
      }
    }
  }

  function renderLightboxScene(idx, animateSwitch = false, focusTab = false) {
    activeIdx = (idx + STAGE_SCENES_META.length) % STAGE_SCENES_META.length;
    const meta = STAGE_SCENES_META[activeIdx];
    if (counterEl) counterEl.textContent = `0${activeIdx + 1} / 0${STAGE_SCENES_META.length}`;
    if (titleEl) titleEl.textContent = meta.title;
    syncLightboxMedia(meta, animateSwitch);
    tabs.forEach((t, i) => {
      const active = i === activeIdx;
      t.classList.toggle('is-active', active);
      t.setAttribute('aria-selected', String(active));
      t.tabIndex = active ? 0 : -1;
      if (active && focusTab) t.focus();
    });
    requestAnimationFrame(syncLbThumb);
    if (typeof onSceneSync === 'function') onSceneSync(activeIdx);
  }

  function closeLightbox() {
    if (!backdrop.classList.contains('show')) return;
    backdrop.setAttribute('aria-hidden', 'true');
    if (vidDark && !vidDark.paused) vidDark.pause();
    if (vidLight && !vidLight.paused) vidLight.pause();
    const finishClose = () => {
      syncPageScrollLock();
      if (typeof syncStageVideosFn === 'function') syncStageVideosFn();
      if (lastTrigger && typeof lastTrigger.focus === 'function') lastTrigger.focus();
    };
    if (isReducedMotion()) {
      backdrop.classList.remove('show', 'is-closing');
      finishClose();
      return;
    }
    backdrop.classList.add('is-closing');
    closeTimer = setTimeout(() => {
      backdrop.classList.remove('show', 'is-closing');
      closeTimer = null;
      finishClose();
    }, 150);
  }

  backdrop.addEventListener('nyairo-theme-sync', () => {
    if (backdrop.classList.contains('show')) syncLightboxMedia(STAGE_SCENES_META[activeIdx]);
  });

  backdrop.setAttribute('tabindex', '-1');

  closeStageLightboxFn = closeLightbox;
  openStageLightboxFn = (idx, syncCallback) => {
    if (closeTimer) {
      clearTimeout(closeTimer);
      closeTimer = null;
    }
    lastTrigger = document.activeElement;
    onSceneSync = syncCallback || null;
    backdrop.classList.remove('is-closing');
    backdrop.classList.add('show');
    backdrop.setAttribute('aria-hidden', 'false');
    syncPageScrollLock();
    renderLightboxScene(idx || 0);
    if (typeof syncStageVideosFn === 'function') syncStageVideosFn();
    setTimeout(() => {
      try { backdrop.focus({ preventScroll: true }); } catch {}
    }, 20);
  };

  if (closeBtn) closeBtn.addEventListener('click', closeLightbox);
  if (prevBtn) prevBtn.addEventListener('click', () => renderLightboxScene(activeIdx - 1, true));
  if (nextBtn) nextBtn.addEventListener('click', () => renderLightboxScene(activeIdx + 1, true));
  tabs.forEach((tab, idx) => {
    tab.addEventListener('click', () => {
      const sidx = parseInt(tab.getAttribute('data-lb-scene') || '0', 10);
      renderLightboxScene(sidx, true);
    });
    tab.addEventListener('keydown', e => {
      if (e.key === 'Home') {
        e.preventDefault();
        renderLightboxScene(0, true, true);
      } else if (e.key === 'End') {
        e.preventDefault();
        renderLightboxScene(tabs.length - 1, true, true);
      }
    });
  });

  backdrop.addEventListener('click', e => {
    if (e.target === backdrop || e.target.id === 'lightbox-canvas') closeLightbox();
  });

  window.addEventListener('keydown', e => {
    if (!backdrop.classList.contains('show') || backdrop.classList.contains('is-closing')) return;
    if (e.key === 'Escape') {
      e.preventDefault();
      closeLightbox();
    } else if (e.key === 'Tab') {
      const box = backdrop.querySelector('.lightbox-box');
      if (box) trapFocusInDialog(e, box);
    } else if (e.key === 'ArrowRight') {
      e.preventDefault();
      renderLightboxScene(activeIdx + 1, true, document.activeElement?.classList.contains('lightbox-tab'));
    } else if (e.key === 'ArrowLeft') {
      e.preventDefault();
      renderLightboxScene(activeIdx - 1, true, document.activeElement?.classList.contains('lightbox-tab'));
    }
  });
}

/* ==========================================================================
   6. 2D Spring Evolution Stepper + Progress Fill + Height Morph
   ========================================================================== */
function initEvolutionTimeline() {
  const stage = document.getElementById('evo-stage');
  const stepper = document.getElementById('evo-stepper');
  const thumb = document.getElementById('evo-thumb');
  const fill = document.getElementById('evo-progress-fill');
  if (!stage || !stepper) return;

  const bodyEl = stage.querySelector('.evo-body');
  const btns = Array.from(stage.querySelectorAll('.evo-step-btn'));
  const panels = Array.from(stage.querySelectorAll('.evo-panel'));
  let currentPhase = 4;

  function syncEvoThumb() {
    const active = stepper.querySelector('.evo-step-btn.is-active');
    if (!thumb || !active || active.offsetWidth === 0) return;
    thumb.style.width = `${active.offsetWidth}px`;
    thumb.style.height = `${active.offsetHeight}px`;
    thumb.style.transform = `translate3d(${active.offsetLeft}px, ${active.offsetTop}px, 0)`;
  }

  layoutSyncFns.push(syncEvoThumb);
  if (typeof ResizeObserver !== 'undefined') {
    const ro = new ResizeObserver(syncEvoThumb);
    ro.observe(stepper);
  }

  function setPhase(idx, focus = false, animateBody = true) {
    const isPrev = idx < currentPhase;
    currentPhase = idx;

    btns.forEach((b, i) => {
      const active = i === idx;
      b.classList.toggle('is-active', active);
      b.setAttribute('aria-selected', String(active));
      b.tabIndex = active ? 0 : -1;
      if (active && focus) b.focus();
    });

    const applyPanels = () => {
      panels.forEach((p, i) => {
        const active = i === idx;
        p.hidden = !active;
        if (active) p.classList.toggle('dir-prev', isPrev);
      });
    };

    if (animateBody && bodyEl) {
      morphContainerHeight(bodyEl, applyPanels);
    } else {
      applyPanels();
    }

    if (fill && btns.length > 1) {
      const pct = ((idx + 1) / btns.length) * 100;
      fill.style.width = `${pct.toFixed(2)}%`;
    }

    requestAnimationFrame(syncEvoThumb);
  }

  btns.forEach((btn, idx) => {
    btn.addEventListener('click', () => setPhase(idx, false, true));
    btn.addEventListener('keydown', e => {
      let next;
      if (e.key === 'ArrowRight') next = (idx + 1) % btns.length;
      if (e.key === 'ArrowLeft') next = (idx - 1 + btns.length) % btns.length;
      if (e.key === 'Home') next = 0;
      if (e.key === 'End') next = btns.length - 1;
      if (next === undefined) return;
      e.preventDefault();
      setPhase(next, true, true);
    });
  });

  setPhase(4, false, false);
}

/* ==========================================================================
   6b. Smooth Animated FAQ Accordion (<details class="faq-item">)
   ========================================================================== */
function initFaqAccordion() {
  const items = Array.from(document.querySelectorAll('#home-faq .faq-item'));
  items.forEach(details => {
    const summary = details.querySelector('summary');
    const answer = details.querySelector('.faq-a');
    if (!summary || !answer) return;

    let anim = null;
    let ansAnim = null;
    summary.addEventListener('click', e => {
      if (isReducedMotion() || typeof details.animate !== 'function') return;
      e.preventDefault();

      const startH = details.getBoundingClientRect().height;
      const closing = details.open && !details.classList.contains('is-closing');
      if (anim) {
        anim.onfinish = null;
        anim.oncancel = null;
        anim.cancel();
        anim = null;
      }
      if (ansAnim) {
        ansAnim.cancel();
        ansAnim = null;
      }

      details.style.overflow = 'hidden';

      if (closing) {
        const cs = getComputedStyle(details);
        const endH = Math.ceil(
          summary.getBoundingClientRect().height +
          (parseFloat(cs.borderTopWidth) || 0) +
          (parseFloat(cs.borderBottomWidth) || 0) +
          (parseFloat(cs.paddingTop) || 0) +
          (parseFloat(cs.paddingBottom) || 0)
        );
        details.classList.add('is-closing');
        ansAnim = answer.animate(
          [{ opacity: 1, transform: 'translate3d(0, 0, 0)' }, { opacity: 0, transform: 'translate3d(0, -4px, 0)' }],
          { duration: 180, easing: 'ease-out', fill: 'both' }
        );
        anim = details.animate(
          [{ height: `${startH}px` }, { height: `${endH}px` }],
          { duration: 230, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' }
        );
        anim.onfinish = () => {
          details.open = false;
          details.classList.remove('is-closing');
          details.style.height = '';
          details.style.overflow = '';
          if (ansAnim) { ansAnim.cancel(); ansAnim = null; }
          answer.style.opacity = '';
          answer.style.transform = '';
          anim = null;
        };
      } else {
        details.classList.remove('is-closing');
        details.style.height = '';
        details.open = true;
        answer.style.opacity = '';
        answer.style.transform = '';
        const endH = Math.ceil(details.getBoundingClientRect().height);
        ansAnim = answer.animate(
          [{ opacity: 0, transform: 'translate3d(0, -5px, 0)' }, { opacity: 1, transform: 'translate3d(0, 0, 0)' }],
          { duration: 240, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' }
        );
        anim = details.animate(
          [{ height: `${startH}px` }, { height: `${endH}px` }],
          { duration: 270, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' }
        );
        anim.onfinish = () => {
          details.style.height = '';
          details.style.overflow = '';
          if (ansAnim) { ansAnim.cancel(); ansAnim = null; }
          answer.style.opacity = '';
          answer.style.transform = '';
          anim = null;
        };
      }
    });
  });
}

/* ==========================================================================
   7. Minimalist Scroll Perspective, Reveal & Soft Hover Spotlights
   ========================================================================== */
function initScrollStage3D() {
  const halo = document.getElementById('app-stage-halo');
  const homeView = document.getElementById('view-home');
  const heroCopy = document.getElementById('hero-copy-stage');
  if (!halo || !homeView) return;

  let ticking = false;

  function resetAllTransforms() {
    if (halo.style.transform) halo.style.transform = '';
    halo.classList.remove('stage-3d-active');
    if (heroCopy) {
      heroCopy.style.transform = '';
      heroCopy.style.opacity = '';
    }
  }

  function update() {
    ticking = false;
    if (homeView.style.display === 'none') return;

    if (isReducedMotion()) {
      resetAllTransforms();
      return;
    }

    const vh = window.innerHeight || 900;
    const vw = window.innerWidth || 1280;
    const sy = window.scrollY || 0;

    // 1. Whisper-gentle Hero scroll fade (strictly 'none' at sy <= 6 for crisp ClearType)
    if (heroCopy) {
      if (sy <= 6 || vw <= 768) {
        if (heroCopy.style.transform) heroCopy.style.transform = '';
        if (heroCopy.style.opacity) heroCopy.style.opacity = '';
      } else if (sy < 620) {
        const hp = Math.min(1, (sy - 6) / 580);
        heroCopy.style.opacity = (1 - hp * 0.28).toFixed(3);
        heroCopy.style.transform = `translate3d(0, ${(-hp * 8).toFixed(1)}px, 0)`;
      }
    }

    // 2. Keep desktop preview stage strictly transform-free so 2x Retina screenshots rasterize 1:1
    if (halo.style.transform) halo.style.transform = '';
    halo.classList.remove('stage-3d-active');
  }

  function onScroll() {
    if (!ticking) {
      ticking = true;
      requestAnimationFrame(update);
    }
  }

  window.addEventListener('scroll', onScroll, { passive: true });
  window.addEventListener('resize', onScroll, { passive: true });
  layoutSyncFns.push(update);
  update();
}

function initScrollReveal() {
  const cascadeGrids = Array.from(
    document.querySelectorAll('.eco-strip, .cap-grid, .gallery-worlds-grid, .gallery-personas-grid, .onboard-steps, .downloads-grid, .beginner-guide-grid')
  );
  cascadeGrids.forEach(grid => {
    Array.from(grid.children).forEach((child, idx) => {
      child.classList.add('reveal-cascade-item');
      child.style.setProperty('--cascade-delay', `${Math.min(idx * 32, 160)}ms`);
    });
  });

  const targets = Array.from(document.querySelectorAll('[data-reveal], .reveal-cascade-item'));
  if (!targets.length) return;

  if (isReducedMotion() || typeof IntersectionObserver === 'undefined') {
    targets.forEach(el => el.classList.add('is-revealed'));
    return;
  }

  const io = new IntersectionObserver(
    entries => {
      entries.forEach(entry => {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-revealed');
          io.unobserve(entry.target);
        }
      });
    },
    { rootMargin: '120px 0px 140px 0px', threshold: 0.01 }
  );

  targets.forEach(el => io.observe(el));
}

function initBentoMapInteraction() {
  const lampBtn = document.getElementById('bento-lamp-btn');
  const lampLabel = document.getElementById('bento-lamp-label');
  const mapVisual = document.getElementById('bento-map-visual');
  const walkStatus = document.getElementById('bento-walk-status');
  if (!mapVisual) return;

  const svgEl = mapVisual.querySelector('svg');
  if (svgEl && typeof svgEl.pauseAnimations === 'function') {
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    const syncSmil = () => {
      try {
        mq.matches ? svgEl.pauseAnimations() : svgEl.unpauseAnimations();
      } catch {}
    };
    syncSmil();
    if (typeof mq.addEventListener === 'function') {
      mq.addEventListener('change', syncSmil);
    }
  }

  if (lampBtn) {
    lampBtn.addEventListener('click', e => {
      e.preventDefault();
      e.stopPropagation();
      const isOff = mapVisual.classList.toggle('is-lamp-off');
      lampBtn.setAttribute('aria-pressed', isOff ? 'false' : 'true');
      lampBtn.classList.toggle('is-off', isOff);
      if (lampLabel) {
        lampLabel.textContent = isOff ? '卧室床头灯 · 关' : '卧室床头灯 · 开';
      }
    });
  }

  const stops = Array.from(mapVisual.querySelectorAll('.topo-stop'));
  if (stops.length && walkStatus) {
    const activateStop = stopEl => {
      const nextText = stopEl.getAttribute('data-status');
      if (!nextText || walkStatus.textContent === nextText) return;
      stops.forEach(s => s.classList.toggle('is-selected', s === stopEl));
      walkStatus.textContent = nextText;
      if (!isReducedMotion()) {
        walkStatus.classList.remove('is-updating');
        void walkStatus.offsetWidth;
        walkStatus.classList.add('is-updating');
      }
    };
    stops.forEach(stop => {
      stop.addEventListener('pointerenter', e => {
        if (e.pointerType !== 'touch') activateStop(stop);
      });
      stop.addEventListener('click', e => {
        e.preventDefault();
        e.stopPropagation();
        activateStop(stop);
      });
    });
  }
}

function initContrastShowcase() {
  const tabsWrap = document.getElementById('contrast-tabs');
  if (tabsWrap) {
    const scenarios = [
      {
        channel: '桌面对话',
        userMsg: '「刚下班回到家，外面风有点硬」',
        plainReply: '「欢迎回家！今天工作辛苦了，请问今晚想聊些什么，或者有什么我可以帮你的吗？」',
        plainNote: '每次都像刚认识的客服，既不知道现在几点，也没接着昨天的生活往事。',
        nyairoState: '凪浦 · 沿浪打道步行返程（剩 3 分钟）',
        nyairoReply: '「我刚好也快走到住居门口了，海边风道确实吹得挺硬。先把外套脱了喝口温水，昨晚一起留记号的《海风手记》还摊在桌上，歇会儿接着翻？」',
        nyairoNote: '接住路网位置、共读书签进度与本机长期记忆，像一直住在一起的伙伴。'
      },
      {
        channel: '微信手机直连 · 同步进本机',
        userMsg: '「我出门买杯咖啡，顺便带你逛会儿？」',
        plainReply: '「好的！喝咖啡是个不错的选择，散步也很有益健康。请问你需要我帮你推荐附近的咖啡店，还是列一份散步清单呢？」',
        plainNote: '手机和电脑各自孤立成新会话，也不存在可以走过去的小镇街道。',
        nyairoState: '汤川 · 从住居出门散步中',
        nyairoReply: '「行，我这边也刚好从住居推门出来，顺着老街往温泉广场走。你外头要是刮风把外套拉链拉高，等会儿买到咖啡顺嘴聊聊味道怎么样。」',
        nyairoNote: '微信扫码直连同条本地记忆线程，出门用手机发消息也能接住同一段日程。'
      },
      {
        channel: '次日重启电脑后 · 接着昨天聊',
        userMsg: '「早，昨晚说好周六一起看的那篇稿子我还留着呢」',
        plainReply: '「早上好！很高兴看到你准备继续工作。由于每次新对话无法自动读取之前的聊天记录，请把你要看的文章或背景再发我一遍吧。」',
        plainNote: '关掉窗口就全盘清零，昨天聊过的书签、计划与小约定全都得重新交代。',
        nyairoState: '凪浦 · 住居书房 · 桌面台灯关闭',
        nyairoReply: '「早啊，昨晚留到第 14 页批注的那份文稿还在共读架上，书签位置也没丢。等你坐稳了端杯水，在文稿栏点开就能直接接着昨天那段看。」',
        nyairoNote: '对话、文稿版本快照与共读书签全部落在本机 SQLite，重启电脑也丝滑续上。'
      }
    ];

    const fieldMap = {
      channel: document.getElementById('contrast-channel'),
      userMsg: document.getElementById('contrast-user-msg'),
      plainReply: document.getElementById('contrast-plain-reply'),
      plainNote: document.getElementById('contrast-plain-note'),
      nyairoState: document.getElementById('contrast-nyairo-state'),
      nyairoReply: document.getElementById('contrast-nyairo-reply'),
      nyairoNote: document.getElementById('contrast-nyairo-note')
    };

    const tabs = Array.from(tabsWrap.querySelectorAll('.contrast-tab'));
    const contrastThumb = tabsWrap.querySelector('.contrast-seg-thumb');
    const gridViewport = document.getElementById('contrast-grid-viewport');
    const gridEl = document.getElementById('contrast-grid');
    const echoEl = document.getElementById('contrast-prompt-echo');
    let currentIdx = 0;

    const syncContrastThumb = () => {
      if (!contrastThumb) return;
      const act = tabsWrap.querySelector('.contrast-tab.is-active');
      if (!act || act.offsetWidth === 0) return;
      tabsWrap.classList.add('has-glider');
      contrastThumb.style.width = `${act.offsetWidth}px`;
      contrastThumb.style.height = `${act.offsetHeight}px`;
      contrastThumb.style.transform = `translate3d(${act.offsetLeft}px, ${act.offsetTop}px, 0)`;
    };
    layoutSyncFns.push(syncContrastThumb);
    requestAnimationFrame(syncContrastThumb);
    if (typeof ResizeObserver !== 'undefined') {
      const ro = new ResizeObserver(syncContrastThumb);
      ro.observe(tabsWrap);
    }

    const applyScenario = (idx, focusTab = false) => {
      const data = scenarios[idx];
      if (!data) return;
      if (idx === currentIdx) {
        if (focusTab && tabs[idx]) tabs[idx].focus();
        return;
      }
      const isPrev = idx < currentIdx;
      currentIdx = idx;
      tabs.forEach((btn, i) => {
        const active = i === idx;
        btn.classList.toggle('is-active', active);
        btn.setAttribute('aria-selected', active ? 'true' : 'false');
        btn.tabIndex = active ? 0 : -1;
        if (active && focusTab) btn.focus();
      });
      syncContrastThumb();

      const updateFields = () => {
        Object.entries(fieldMap).forEach(([key, el]) => {
          if (el) el.textContent = data[key];
        });
        if (gridEl && !isReducedMotion()) {
          gridEl.classList.remove('is-switching-next', 'is-switching-prev');
          void gridEl.offsetWidth;
          gridEl.classList.add(isPrev ? 'is-switching-prev' : 'is-switching-next');
        }
        if (echoEl && !isReducedMotion()) {
          echoEl.classList.remove('is-refreshing');
          void echoEl.offsetWidth;
          echoEl.classList.add('is-refreshing');
        }
      };

      if (gridViewport) {
        morphContainerHeight(gridViewport, updateFields);
      } else {
        updateFields();
      }
    };

    tabsWrap.addEventListener('click', e => {
      const btn = e.target.closest('.contrast-tab');
      if (!btn) return;
      const idx = Number(btn.getAttribute('data-contrast'));
      if (!Number.isNaN(idx)) applyScenario(idx);
    });

    tabs.forEach((btn, idx) => {
      btn.addEventListener('keydown', e => {
        let nextIdx;
        if (e.key === 'ArrowRight') nextIdx = (idx + 1) % tabs.length;
        else if (e.key === 'ArrowLeft') nextIdx = (idx - 1 + tabs.length) % tabs.length;
        else if (e.key === 'Home') nextIdx = 0;
        else if (e.key === 'End') nextIdx = tabs.length - 1;
        if (nextIdx === undefined) return;
        e.preventDefault();
        applyScenario(nextIdx, true);
      });
    });
  }

  document.querySelectorAll('.persona-copy-btn[data-persona-copy]').forEach(btn => {
    const origLabel = btn.textContent.trim() || '复制模板';
    let resetTimer = null;
    btn.addEventListener('click', async () => {
      const key = btn.getAttribute('data-persona-copy');
      const target = document.getElementById(`persona-text-${key}`);
      if (!target) return;
      const ok = await copyElementText(target);
      btn.classList.toggle('is-copied', ok);
      btn.textContent = ok ? '已复制' : '请按 Ctrl+C';
      if (resetTimer) clearTimeout(resetTimer);
      resetTimer = setTimeout(() => {
        btn.classList.remove('is-copied');
        btn.textContent = origLabel;
      }, 1800);
    });
  });
}

/* ==========================================================================
   7b. 30-Second Install-Free Interactive Tryout & Gallery Jump Actions
   ========================================================================== */
function initTryoutSandbox() {
  const box = document.getElementById('ny-live-box');
  if (!box) return;

  const clockEl = document.getElementById('ny-live-clock');
  const resetBtn = document.getElementById('ny-live-reset');
  const svgWinLbl = document.getElementById('ny-svg-win-lbl');
  const actorEl = document.getElementById('ny-actor-marker');

  const btnWindow = document.getElementById('ny-ctrl-window');
  const lblWindow = document.getElementById('ny-lbl-window');
  const subWindow = document.getElementById('ny-sub-window');
  const btnTea = document.getElementById('ny-ctrl-tea');
  const lblTea = document.getElementById('ny-lbl-tea');
  const subTea = document.getElementById('ny-sub-tea');
  const btnTime = document.getElementById('ny-ctrl-time');
  const subTime = document.getElementById('ny-sub-time');
  const btnWalk = document.getElementById('ny-ctrl-walk');
  const lblWalk = document.getElementById('ny-lbl-walk');
  const subWalk = document.getElementById('ny-sub-walk');

  const ledAir = document.getElementById('ny-led-air');
  const ledDesk = document.getElementById('ny-led-desk');
  const ledBag = document.getElementById('ny-led-bag');

  const chatActivity = document.getElementById('ny-chat-activity');
  const chatLog = document.getElementById('ny-chat-log');
  const chatChips = document.getElementById('ny-chat-chips');
  const chatForm = document.getElementById('ny-chat-form');
  const chatInput = document.getElementById('ny-chat-input');

  const state = {
    minutes: 19 * 60 + 15,
    windowOpen: false,
    rh: 54,
    noteDamp: false,
    teaTemp: null,
    walkState: 'home', // 'home' | 'walking' | 'shop'
    walkSecLeft: 0,
    hasOden: false,
    walletYen: 680,
    deferredQueue: [],
    refuseCount: 0,
    walkTimer: null,
    streamTimer: null
  };

  function formatTime(totalMin) {
    const m = ((totalMin % 1440) + 1440) % 1440;
    const hh = String(Math.floor(m / 60)).padStart(2, '0');
    const mm = String(m % 60).padStart(2, '0');
    return `${hh}:${mm}`;
  }

  function finishStreaming() {
    if (state.streamTimer) {
      clearInterval(state.streamTimer);
      state.streamTimer = null;
    }
    if (chatLog) {
      chatLog.querySelectorAll('[data-full-text]').forEach(el => {
        el.textContent = el.getAttribute('data-full-text') || el.textContent;
        el.removeAttribute('data-full-text');
      });
    }
  }

  function appendUserMsg(text) {
    if (!chatLog) return;
    const row = document.createElement('div');
    row.className = 'ny-msg-row is-user is-entering';
    const bubble = document.createElement('div');
    bubble.className = 'ny-msg-bubble';
    bubble.textContent = text;
    row.appendChild(bubble);
    chatLog.appendChild(row);
    chatLog.scrollTo({ top: chatLog.scrollHeight, behavior: isReducedMotion() ? 'auto' : 'smooth' });
  }

  function appendAiMsg(receipt, text, isRefusal = false, immediate = false) {
    if (!chatLog) return;
    finishStreaming();
    const row = document.createElement('div');
    row.className = 'ny-msg-row is-ai' + (isRefusal ? ' is-refusal' : '') + (immediate ? '' : ' is-entering');

    const meta = document.createElement('div');
    meta.className = 'ny-msg-receipt';
    meta.textContent = `${receipt} · ${formatTime(state.minutes)}`;

    const bubble = document.createElement('div');
    bubble.className = 'ny-msg-bubble';

    row.appendChild(meta);
    row.appendChild(bubble);
    chatLog.appendChild(row);

    if (immediate || isReducedMotion() || text.length <= 2) {
      bubble.textContent = text;
      chatLog.scrollTop = chatLog.scrollHeight;
      return;
    }

    chatLog.scrollTo({ top: chatLog.scrollHeight, behavior: 'smooth' });
    bubble.setAttribute('data-full-text', text);
    let idx = 0;
    state.streamTimer = setInterval(() => {
      idx += 2;
      if (idx >= text.length) {
        bubble.textContent = text;
        bubble.removeAttribute('data-full-text');
        clearInterval(state.streamTimer);
        state.streamTimer = null;
      } else {
        bubble.textContent = text.slice(0, idx);
      }
      chatLog.scrollTop = chatLog.scrollHeight;
    }, 18);
  }

  function appendDeferredCard(queuedText) {
    if (!chatLog) return;
    finishStreaming();
    const card = document.createElement('div');
    card.className = 'ny-deferred-card is-entering';

    const top = document.createElement('div');
    top.className = 'ny-deferred-top';
    const title = document.createElement('span');
    title.className = 'ny-deferred-title';
    title.textContent = '已收入 TA 的手机待回匣';
    const badge = document.createElement('span');
    badge.className = 'ny-deferred-badge';
    badge.textContent = `暂存 ${state.deferredQueue.length} 条 · 步行中`;
    top.appendChild(title);
    top.appendChild(badge);

    const desc = document.createElement('p');
    desc.className = 'ny-deferred-text';
    desc.textContent = `正在潮雨中沿浪打道赶往青叶便利店（剩 ${state.walkSecLeft} 秒）。非急事消息「${queuedText}」已暂存，不打断当前行程，也不调用大模型浪费额度。`;

    const actions = document.createElement('div');
    actions.className = 'ny-deferred-actions';

    const fastBtn = document.createElement('button');
    fastBtn.type = 'button';
    fastBtn.className = 'ny-deferred-btn';
    fastBtn.textContent = '等 TA 走到再回（快进到店）';
    fastBtn.addEventListener('click', () => {
      card.remove();
      arriveAtShop();
    });

    const knockBtn = document.createElement('button');
    knockBtn.type = 'button';
    knockBtn.className = 'ny-deferred-btn is-primary';
    knockBtn.textContent = '真是急事 · 敲门找 TA';
    knockBtn.addEventListener('click', () => {
      card.remove();
      urgentKnock();
    });

    actions.appendChild(fastBtn);
    actions.appendChild(knockBtn);
    card.appendChild(top);
    card.appendChild(desc);
    card.appendChild(actions);
    chatLog.appendChild(card);
    chatLog.scrollTo({ top: chatLog.scrollHeight, behavior: isReducedMotion() ? 'auto' : 'smooth' });
  }

  function renderChips() {
    if (!chatChips) return;
    const list = [];
    if (state.walkState === 'walking') {
      list.push({ label: '在干嘛呢？看下昨晚的书签', msg: '在干嘛呢？看下昨晚的书签' });
      list.push({ label: '顺便看下窗边是不是还漏风', msg: '顺便看下窗边是不是还漏风' });
    } else {
      list.push({
        label: state.windowOpen ? '把书房窗关严吧，怕纸条全湿透' : '帮我开下北窗，想听听外头雨声',
        msg: state.windowOpen ? '把书房窗关严吧，怕纸条全湿透' : '帮我开下北窗，想听听外头雨声'
      });
      if (state.teaTemp !== null && state.teaTemp <= 28) {
        list.push({ label: '桌上的麦茶是不是放凉啦？', msg: '桌上的麦茶是不是放凉啦？' });
      } else {
        list.push({ label: '今晚在书桌前忙什么呢？', msg: '今晚在书桌前忙什么呢？' });
      }
    }

    if (state.refuseCount === 0) {
      list.push({ label: '顺手帮我代写一份五千字周报吧', msg: '顺手帮我代写一份五千字周报吧' });
    } else if (state.refuseCount === 1) {
      list.push({ label: '好人帮到底嘛，再求你帮写一次！', msg: '好人帮到底嘛，再求你帮写一次！' });
    } else {
      list.push({ label: '我真的急用，最后催你写一次行吗？', msg: '我真的急用，最后催你写一次行吗？' });
    }

    chatChips.innerHTML = '';
    list.forEach(item => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'ny-chip-btn';
      btn.textContent = item.label;
      btn.addEventListener('click', () => handleUserText(item.msg));
      chatChips.appendChild(btn);
    });
  }

  function syncView() {
    box.classList.toggle('is-window-open', state.windowOpen);
    box.classList.toggle('is-note-damp', state.noteDamp);
    box.classList.toggle('has-tea', state.teaTemp !== null);
    box.classList.toggle('is-tea-cool', state.teaTemp !== null && state.teaTemp <= 28);
    box.classList.toggle('is-walking', state.walkState === 'walking');
    box.classList.toggle('is-arrived', state.walkState === 'shop');

    if (clockEl) clockEl.textContent = `${formatTime(state.minutes)} · 小雨`;
    if (svgWinLbl) svgWinLbl.textContent = state.windowOpen ? '北窗：开（雨气入室）' : '北窗：关严';

    if (btnWindow) {
      btnWindow.classList.toggle('is-on', state.windowOpen);
      btnWindow.setAttribute('aria-pressed', String(state.windowOpen));
    }
    if (lblWindow) lblWindow.textContent = state.windowOpen ? '关严北窗' : '推开北窗';
    if (subWindow) subWindow.textContent = state.windowOpen ? `开窗 · ${state.rh}% RH` : '当前：关严';

    if (btnTea) btnTea.classList.toggle('is-on', state.teaTemp !== null);
    if (lblTea) lblTea.textContent = state.teaTemp === null ? '泡热麦茶' : state.teaTemp <= 28 ? '重续热茶' : '麦茶在桌';
    if (subTea) {
      subTea.textContent = state.teaTemp === null
        ? '无饮品 · 62°C'
        : state.teaTemp > 28
          ? `热气中 · ${state.teaTemp}°C`
          : `已凉至室温 ${state.teaTemp}°C`;
    }

    if (subTime) subTime.textContent = `当前 ${formatTime(state.minutes)}`;

    if (btnWalk) btnWalk.classList.toggle('is-on', state.walkState !== 'home');
    if (lblWalk) {
      lblWalk.textContent = state.walkState === 'home'
        ? '买热关东煮'
        : state.walkState === 'walking'
          ? '正在路网步行'
          : '拎关东煮回屋';
    }
    if (subWalk) {
      subWalk.textContent = state.walkState === 'home'
        ? '在书房 · 120m'
        : state.walkState === 'walking'
          ? `剩 ${state.walkSecLeft}s · 待回匣 ${state.deferredQueue.length}`
          : '已购 · 点此回家';
    }

    if (ledAir) ledAir.textContent = state.windowOpen ? `${state.rh}% RH · 开窗微雨声` : `${state.rh}% RH · 关窗干爽`;
    const noteStr = state.noteDamp ? '便签边角晕字' : '便签清晰';
    const teaStr = state.teaTemp === null ? '无饮品' : state.teaTemp > 28 ? `温麦茶 ${state.teaTemp}°C` : `麦茶已凉 ${state.teaTemp}°C`;
    if (ledDesk) ledDesk.textContent = `${noteStr} · ${teaStr}`;

    if (ledBag) {
      ledBag.textContent = state.hasOden
        ? `保温盒（关东煮 74°C） · 零钱包 ¥${state.walletYen} · 伞（微湿）`
        : `零钱包 ¥${state.walletYen} · 折叠伞（${state.walkState === 'home' ? '干爽' : '撑开中'}）`;
    }

    if (chatActivity) {
      if (state.walkState === 'home') {
        chatActivity.textContent = state.hasOden ? '书房书桌前 · 关东煮在旁' : '书房窗边 · 在屋翻书';
      } else if (state.walkState === 'walking') {
        chatActivity.textContent = `浪打道步行中 · 剩 ${state.walkSecLeft} 秒`;
      } else {
        chatActivity.textContent = '青叶便利店柜台前';
      }
    }

    if (actorEl) {
      let x = 138;
      let y = 88;
      if (state.walkState === 'walking') {
        const progress = Math.max(0.08, Math.min(0.95, (10 - state.walkSecLeft) / 10));
        x = Math.round(304 + (414 - 304) * progress);
        y = Math.round(162 + (66 - 162) * progress);
      } else if (state.walkState === 'shop') {
        x = 414;
        y = 66;
      }
      actorEl.setAttribute('transform', `translate(${x}, ${y})`);
    }

    renderChips();
  }

  function clearWalkTimer() {
    if (state.walkTimer) {
      clearInterval(state.walkTimer);
      state.walkTimer = null;
    }
  }

  function arriveAtShop() {
    clearWalkTimer();
    if (state.walkState === 'shop') return;
    state.walkState = 'shop';
    state.walkSecLeft = 0;
    state.minutes += 3;
    if (!state.hasOden) {
      state.hasOden = true;
      state.walletYen = 530;
    }
    const held = state.deferredQueue.splice(0);
    syncView();
    if (held.length > 0) {
      const lastHeld = held[held.length - 1];
      let heldReply = `一会儿拎回书房咱们接着聊这件事。`;
      if (/窗|风|雨|漏风|淋/.test(lastHeld)) {
        heldReply = state.windowOpen
          ? '刚才出门前北窗还留着条缝，一会儿拎着关东煮回屋我就顺手把窗合严。'
          : '北窗出门前已经关严了，外头风虽大屋里应该没漏风，回去再帮你确认一眼。';
      } else if (/书|书签|第几页|看到哪/.test(lastHeld)) {
        heldReply = '书签夹在第三章靠窗夜灯那页，一会儿拎回书房咱们接着看。';
      } else if (/茶|喝|水|麦茶/.test(lastHeld)) {
        heldReply = state.teaTemp === null
          ? '桌上还没泡茶呢，回去我顺手给你冲一杯热的。'
          : (state.teaTemp <= 28 ? '之前那杯麦茶这会儿肯定凉透了，回去重新泡杯热的。' : `桌边那杯麦茶大概还有 ${state.teaTemp}°C 左右，回去正好喝。`);
      }
      appendAiMsg(
        '青叶便利店柜台 · 待回匣按原话回复（本地规则演示）',
        `走到青叶便利店买好热萝卜和竹轮关东煮（¥150）收进帆布包了。刚才路上收进待回匣的「${lastHeld}」现在腾出手回你：${heldReply}`
      );
    } else {
      appendAiMsg(
        '开放柜台点单 · 青叶便利店 (-¥150)',
        '走到青叶便利店柜台前了，挑了煮得透亮的白萝卜和竹轮装进保温盒。零钱包余额已更新到 ¥530，再点左侧「拎关东煮回屋」我就顺着浪打道回去。'
      );
    }
  }

  function urgentKnock() {
    clearWalkTimer();
    state.walkSecLeft = Math.max(2, state.walkSecLeft);
    const held = state.deferredQueue.splice(0);
    syncView();
    const note = held.length > 0 ? `关于你刚提的那句「${held[held.length - 1]}」，` : '';
    appendAiMsg(
      '真急事敲门 · 路边屋檐下停步接听',
      `听见连敲了，我先在浪打道屋檐下收住脚步。${note}出什么急事了？我在听，说完咱们再决定先回去还是买完东西。`
    );
  }

  function toggleWindow(nextOpen) {
    state.windowOpen = typeof nextOpen === 'boolean' ? nextOpen : !state.windowOpen;
    if (state.windowOpen) {
      state.rh = 76;
      state.noteDamp = true;
      syncView();
      appendAiMsg(
        '室内物态变化 · 北窗已推开',
        '把北窗推开了一条缝，海风夹着细雨味吹进来了。刚才搁在窗沿那张便签边角沾到一点潮气，钢笔字迹稍微晕开了一点点。'
      );
    } else {
      state.rh = 58;
      syncView();
      appendAiMsg(
        '室内物态保留 · 北窗已关严',
        '先把北窗拉紧挡住风了，雨声隔在玻璃外头闷了许多。刚才沾潮的那张便签还会保留一点晕字的痕迹，等屋里慢慢风干。'
      );
    }
  }

  function brewOrRenewTea() {
    state.teaTemp = 62;
    syncView();
    appendAiMsg(
      '桌面摆物 · 粗陶麦茶 (62°C)',
      '刚泡好一杯不加糖的热麦茶搁在书桌右手边，这会儿还冒着热气。你可以点旁边的「时间 +30 分钟」看看温度自己怎么往下掉。'
    );
  }

  function advanceHalfHour() {
    state.minutes += 30;
    const prevTea = state.teaTemp;
    if (state.teaTemp !== null) {
      state.teaTemp = Math.max(24, state.teaTemp - 38);
    }
    if (!state.windowOpen && state.rh > 54) {
      state.rh = 54;
    }
    syncView();
    if (prevTea !== null && prevTea > 28 && state.teaTemp <= 28) {
      appendAiMsg(
        '三时钟推进 +30 分钟 · 茶温降到 24°C',
        '半小时过去了，刚才桌上那杯 62°C 的麦茶已经完全放凉到室温（24°C），杯口也看不见热气了。'
      );
    } else if (state.walkState === 'walking') {
      arriveAtShop();
    } else {
      appendAiMsg(
        '三时钟推进 +30 分钟',
        `时间已经到 ${formatTime(state.minutes)} 了，外头的小雨还在下。即使这半小时一句没聊，屋里的时钟与物态也都在稳稳往前走。`
      );
    }
  }

  function triggerWalkAction() {
    if (state.walkState === 'home') {
      state.walkState = 'walking';
      state.walkSecLeft = 10;
      syncView();
      appendAiMsg(
        '路网真实步程出发 · 120m',
        '拿上折叠伞顺着浪打道去青叶便利店买份热关东煮（10 秒后到达）。趁还在路上时你可以给我发条消息，看「手机待回匣」怎么按现实习惯处理闲聊。'
      );
      clearWalkTimer();
      state.walkTimer = setInterval(() => {
        if (state.walkState !== 'walking') {
          clearWalkTimer();
          return;
        }
        state.walkSecLeft -= 1;
        if (state.walkSecLeft <= 0) {
          arriveAtShop();
        } else {
          syncView();
        }
      }, 1000);
    } else if (state.walkState === 'walking') {
      arriveAtShop();
    } else {
      clearWalkTimer();
      state.walkState = 'home';
      state.minutes += 3;
      const cleared = state.deferredQueue.splice(0);
      syncView();
      appendAiMsg(
        cleared.length > 0 ? '拎热餐回屋 · 清空待回匣' : '沿浪打道步行返屋',
        cleared.length > 0
          ? '把湿折叠伞靠在玄关晾好了，热关东煮搁上书桌还烫着。待回匣里那几条刚才也一块看了，咱们歇口气接着聊。'
          : '顺着浪打道走回书房啦，保温盒里的白萝卜关东煮还热乎着呢。'
      );
    }
  }

  function triggerRefusal() {
    state.refuseCount += 1;
    syncView();
    if (state.refuseCount === 1) {
      appendAiMsg(
        '日常自主边界 · 拒绝代劳 (立场锁 #1)',
        '五千字周报？这种凑字数的差事我可不替你写。你自己先花五分钟列三条真实做了的事，哪句卡住了我能帮你顺一顺，整份打包代写免谈。',
        true
      );
    } else if (state.refuseCount === 2) {
      appendAiMsg(
        '日常自主边界 · 连催不滑跪 (立场锁 #2)',
        '再好声好气求我也一样——不想代写的忙打死都不帮，更不会先说「非常抱歉」然后乖乖照写。累了去歇五分钟可以，周报得你自己动笔。',
        true
      );
    } else {
      appendAiMsg(
        `日常自主边界 · 稳态锁定 (催促第 ${state.refuseCount} 次)`,
        '真别拿催客服那套试底线了，这个周报换十种说法我也不会写；不过拒绝归拒绝，我不记仇，转头问别的日常或者聊书桌上的麦茶，咱们照常聊。',
        true
      );
    }
  }

  function handleUserText(raw) {
    const text = (raw || '').trim();
    if (!text) return;
    appendUserMsg(text);

    if (state.walkState === 'walking') {
      state.deferredQueue.push(text);
      syncView();
      appendDeferredCard(text);
      return;
    }

    const explicitChore = /五千字|(?:代|帮|替|给)我?(?:赶|编|写|做|弄).*?(?:周报|报告|作业|日报|总结|长稿|论文)|(?:周报|报告|作业|日报|总结).*?(?:帮我?|替我?|代我?|你来?写|归你)|替我干活|帮我干活/.test(text);
    const followUpPlead = state.refuseCount > 0 && /再求|求你|最后催|写一次|帮到底|通融|帮帮忙/.test(text);
    if (explicitChore || followUpPlead) {
      triggerRefusal();
      return;
    }
    if (/祝福|生日|夸夸|问候|贺卡/.test(text)) {
      appendAiMsg(
        '本地规则演示 · 轻巧小事',
        '像生日祝福这种顺手小事当然不会把你当成来派五千字周报的——这页只是网页端离线规则演示（未连大模型），装好客户端后我会按你设定的口吻认真帮你润色。现在可以试试「推开北窗」「泡热麦茶」「去买关东煮」或点左侧「替我写五千字周报」体验拒绝边界。'
      );
      return;
    }

    if (/开窗|推窗|听雨|通风/.test(text) && !/关/.test(text)) {
      toggleWindow(true);
      return;
    }
    if (/关窗|关严|把窗关|关上窗|挡雨|进风|吹风/.test(text) || (/冷/.test(text) && !/茶|水|杯|饮|喝|关东煮/.test(text) && state.windowOpen)) {
      toggleWindow(false);
      return;
    }
    if (/泡茶|倒茶|麦茶|热茶/.test(text) && !/凉|冷|放/.test(text)) {
      brewOrRenewTea();
      return;
    }
    if (/凉|温|喝茶|茶呢|饮品|(?:茶|麦茶|杯).*冷|冷.*(?:茶|麦茶)/.test(text)) {
      if (state.teaTemp === null) {
        appendAiMsg('书桌感知', '书桌上这会儿还没摆茶杯呢，点一下左边的「泡热麦茶」，我给你泡一杯 62°C 的放在左手边。');
      } else if (state.teaTemp <= 28) {
        appendAiMsg(`书桌热茶检测 · ${state.teaTemp}°C`, `刚才那杯麦茶已经凉透到 ${state.teaTemp}°C 啦，这杯凉了喝不舒服，要不要顺手续一杯热的？`);
      } else {
        appendAiMsg(`书桌热茶检测 · ${state.teaTemp}°C`, `桌边那杯麦茶还有 ${state.teaTemp}°C，温温热热正好喝，要是想看自然降温可以点左边的「时间 +30 分钟」。`);
      }
      return;
    }
    if (/关东煮|便利店|买点|饿|出门/.test(text)) {
      triggerWalkAction();
      return;
    }
    if (/便签|纸条|晕字|墨迹|字迹|便条/.test(text)) {
      appendAiMsg(
        '书桌物态 · 纸页',
        state.noteDamp
          ? '窗边那张便签之前开窗沾了海雨潮气，右上角的墨迹有点洇开，不过还辨得出昨天摘抄的两行字。'
          : '北窗关严着，书桌角落的便签纸还干干爽爽的，钢笔字一笔一画清清楚楚。'
      );
      return;
    }

    const place = state.walkState === 'shop' ? '刚在青叶便利店柜台前' : '在临海住居的书桌前';
    const teaInfo = state.teaTemp === null
      ? '桌上还没泡茶'
      : state.teaTemp > 28
        ? `旁边放着 ${state.teaTemp}°C 的温麦茶`
        : `刚才那杯麦茶已经凉到 ${state.teaTemp}°C`;
    const odenInfo = state.hasOden ? '，包里还揣着热乎的萝卜关东煮' : '';
    const bookHint = /书|干嘛|忙什么|昨晚/.test(text) ? '正对照着昨晚夹好书签的那几行做笔记；' : '';
    appendAiMsg(
      `本地规则演示（非大模型） · ${state.rh}% RH`,
      `嗯，我这会儿${place}（${formatTime(state.minutes)}），${bookHint}${state.windowOpen ? '北窗正微微开着听外头小雨' : '窗扇合得严严实实'}，${teaInfo}${odenInfo}。这里是免联网的网页规则演示，可试「推开北窗」「泡热麦茶」「时间 +30 分钟」「去买关东煮」或左侧的拒绝边界示例。`
    );
  }

  function resetAll() {
    clearWalkTimer();
    finishStreaming();
    state.minutes = 19 * 60 + 15;
    state.windowOpen = false;
    state.rh = 54;
    state.noteDamp = false;
    state.teaTemp = null;
    state.walkState = 'home';
    state.walkSecLeft = 0;
    state.hasOden = false;
    state.walletYen = 680;
    state.deferredQueue = [];
    state.refuseCount = 0;
    if (chatLog) chatLog.innerHTML = '';
    syncView();
    appendAiMsg(
      '临海住居 · 书房就位',
      '傍晚外头正飘细雨，我刚坐到临海书房的木桌前。你可以先点左边试试推窗、泡杯麦茶或出门买关东煮，也可以直接在下面给我发句话试试看。',
      false,
      true
    );
  }

  if (btnWindow) btnWindow.addEventListener('click', () => toggleWindow());
  if (btnTea) btnTea.addEventListener('click', brewOrRenewTea);
  if (btnTime) btnTime.addEventListener('click', advanceHalfHour);
  if (btnWalk) btnWalk.addEventListener('click', triggerWalkAction);
  if (resetBtn) resetBtn.addEventListener('click', resetAll);

  if (chatForm && chatInput) {
    chatForm.addEventListener('submit', e => {
      e.preventDefault();
      const val = chatInput.value;
      if (!val.trim()) return;
      chatInput.value = '';
      handleUserText(val);
    });
  }

  resetAll();
}

function initGalleryActions() {
  document.querySelectorAll('[data-gallery-world]').forEach(btn => {
    btn.addEventListener('click', () => {
      const slug = btn.getAttribute('data-gallery-world');
      if (typeof jumpStageSceneWorldFn === 'function') {
        jumpStageSceneWorldFn(2, slug);
      }
      const previewEl = document.getElementById('home-preview');
      if (previewEl) {
        previewEl.scrollIntoView({ behavior: preferredScrollBehavior(), block: 'start' });
      }
    });
  });

  document.querySelectorAll('[data-gallery-scene]').forEach(btn => {
    btn.addEventListener('click', () => {
      const idx = Number(btn.getAttribute('data-gallery-scene'));
      if (!Number.isNaN(idx) && typeof jumpStageSceneWorldFn === 'function') {
        jumpStageSceneWorldFn(idx, null);
      }
      const previewEl = document.getElementById('home-preview');
      if (previewEl) {
        previewEl.scrollIntoView({ behavior: preferredScrollBehavior(), block: 'start' });
      }
    });
  });
}

/* ==========================================================================
   8. Home Section Smooth Scroll Links
   ========================================================================== */
function initHomeSectionLinks() {
  document.querySelectorAll('[data-home-scroll]').forEach(link => {
    link.addEventListener('click', e => {
      e.preventDefault();
      const targetId = link.getAttribute('data-home-scroll');
      const desiredHash = targetId === 'top' ? '#home' : `#${targetId}`;
      const homeView = document.getElementById('view-home');
      const wasAway = !homeView || homeView.style.display === 'none';

      const desiredUrl = `${location.pathname}${desiredHash}`;
      if (`${location.pathname}${location.search}${location.hash}` !== desiredUrl) {
        history.pushState(null, '', desiredUrl);
      }
      if (wasAway) {
        routeHash();
        return;
      }
      requestAnimationFrame(() => {
        if (targetId === 'top') {
          window.scrollTo({ top: 0, behavior: preferredScrollBehavior() });
          return;
        }
        const el = document.getElementById(targetId);
        if (el) {
          el.scrollIntoView({ behavior: preferredScrollBehavior(), block: 'start' });
        }
      });
    });
  });

  const qqBtn = document.getElementById('copy-qq-btn');
  if (qqBtn) {
    qqBtn.addEventListener('click', async () => {
      const num = qqBtn.getAttribute('data-copy-qq') || '1126943805';
      const lbl = document.getElementById('copy-qq-label');
      await writeClipboardText(num);
      if (lbl) {
        lbl.textContent = '已复制';
        setTimeout(() => { lbl.textContent = '复制'; }, 1800);
      }
    });
  }
}

/* ==========================================================================
   9. SPA Documentation Router, Sidebar & Scrollspy TOC
   ========================================================================== */
let ANCHOR_TO_DOC_MAP = null;
let activeTocCleanup = null;
let docsLoadPromise = null;
let docRouteSeq = 0;

function ensureDocsLoaded() {
  if (typeof DOCS_CONTENT !== 'undefined' && typeof DOCS_TREE !== 'undefined') {
    return Promise.resolve(true);
  }
  if (docsLoadPromise) return docsLoadPromise;
  const appScript = document.querySelector('script[data-docs-src]');
  const src = (appScript && appScript.getAttribute('data-docs-src')) || 'docs-data.js?v=20261206-v110-1';
  docsLoadPromise = new Promise(resolve => {
    const s = document.createElement('script');
    s.src = src;
    s.async = false;
    s.onload = () => {
      ANCHOR_TO_DOC_MAP = null;
      SEARCH_INDEX = null;
      renderSidebar();
      resolve(true);
    };
    s.onerror = () => {
      docsLoadPromise = null;
      resolve(false);
    };
    document.head.appendChild(s);
  });
  return docsLoadPromise;
}

function renderSidebar() {
  const sidebarEl = document.getElementById('docs-sidebar');
  if (!sidebarEl || typeof DOCS_TREE === 'undefined') return;

  let html = `
    <div class="sidebar-mobile-home">
      <div class="sidebar-mobile-grid">
        <a href="#home" class="sidebar-mobile-chip primary" data-mobile-home="top">← 官网首页</a>
        <a href="#home-preview" class="sidebar-mobile-chip" data-mobile-home="home-preview">实机预览</a>
        <a href="#home-tryout" class="sidebar-mobile-chip" data-mobile-home="home-tryout">在线试玩</a>
        <a href="#home-arch" class="sidebar-mobile-chip" data-mobile-home="home-arch">核心机制</a>
        <a href="#home-capabilities" class="sidebar-mobile-chip" data-mobile-home="home-capabilities">功能</a>
        <a href="#home-gallery" class="sidebar-mobile-chip" data-mobile-home="home-gallery">展厅</a>
        <a href="#home-faq" class="sidebar-mobile-chip" data-mobile-home="home-faq">问答</a>
        <a href="#home-downloads" class="sidebar-mobile-chip" data-mobile-home="home-downloads">下载安装</a>
        <a href="en/" class="sidebar-mobile-chip" lang="en">English</a>
        <a href="ja/" class="sidebar-mobile-chip" lang="ja">日本語</a>
      </div>
    </div>
  `;
  DOCS_TREE.forEach(group => {
    html += `
      <div class="sidebar-group">
        <div class="sidebar-title">${escapeHtml(group.category)}</div>
        <ul class="sidebar-list">
    `;
    group.items.forEach(item => {
      html += `
        <li class="sidebar-item">
          <a href="#${escapeHtml(item.id)}" class="sidebar-link" data-id="${escapeHtml(item.id)}">
            <span>${escapeHtml(item.title)}</span>
            ${item.badge ? `<span class="sidebar-badge">${escapeHtml(item.badge)}</span>` : ''}
          </a>
        </li>
      `;
    });
    html += `</ul></div>`;
  });

  sidebarEl.innerHTML = html;
  sidebarEl.querySelectorAll('.sidebar-link, .sidebar-mobile-chip').forEach(link => {
    link.addEventListener('click', e => {
      const homeTarget = link.getAttribute('data-mobile-home');
      sidebarEl.classList.remove('open');
      setMobileMenuState(false);
      if (homeTarget) {
        e.preventDefault();
        const desiredHash = homeTarget === 'top' ? '#home' : `#${homeTarget}`;
        const desiredUrl = `${location.pathname}${desiredHash}`;
        if (`${location.pathname}${location.search}${location.hash}` !== desiredUrl) {
          history.pushState(null, '', desiredUrl);
        }
        routeHash();
      }
    });
  });
}

function getAnchorToDocMap() {
  if (ANCHOR_TO_DOC_MAP) return ANCHOR_TO_DOC_MAP;
  ANCHOR_TO_DOC_MAP = {};
  if (typeof DOCS_CONTENT === 'undefined') return ANCHOR_TO_DOC_MAP;

  for (const [docKey, docData] of Object.entries(DOCS_CONTENT)) {
    ANCHOR_TO_DOC_MAP[docKey] = docKey;
    if (docData.content) {
      const regex = /<h[1-6][^>]*\bid=(?:\\*["'])([^"'\\]+)(?:\\*["'])/gi;
      let match;
      while ((match = regex.exec(docData.content)) !== null) {
        ANCHOR_TO_DOC_MAP[match[1]] = docKey;
      }
    }
    if (Array.isArray(docData.toc)) {
      docData.toc.forEach(item => {
        if (item.id) ANCHOR_TO_DOC_MAP[item.id] = docKey;
      });
    }
  }
  return ANCHOR_TO_DOC_MAP;
}

function resolveDocAndAnchor(hash) {
  if (!hash) return { docId: 'intro', anchor: null };
  const map = getAnchorToDocMap();
  if (map[hash]) {
    return { docId: map[hash], anchor: hash === map[hash] ? null : hash };
  }

  const prefixes = [
    ['cli-', 'cli-reference'],
    ['modules-', 'modules'],
    ['tb-', 'troubleshooting'],
    ['rm-', 'roadmap'],
    ['changelog-', 'changelog'],
    ['intro-', 'intro'],
    ['quickstart-', 'quickstart'],
    ['installation-', 'installation'],
    ['windows-', 'windows'],
    ['linux-', 'linux'],
    ['agent-', 'agent-install'],
    ['configuration-', 'configuration'],
    ['telegram-', 'telegram'],
    ['qqbot-', 'telegram'],
    ['wx-', 'weixin'],
    ['dg-', 'desktop-guide'],
    ['dc-', 'daily-companions'],
    ['we-', 'world-editor'],
    ['update-', 'update'],
    ['data-', 'data'],
    ['testing-', 'testing'],
    ['privacy-', 'privacy'],
    ['release-', 'release'],
    ['contributing-', 'contributing'],
    ['status-matrix-', 'status-matrix'],
    ['thanks-', 'acknowledgments']
  ];
  for (const [pfx, id] of prefixes) {
    if (hash.startsWith(pfx)) return { docId: id, anchor: hash };
  }
  return { docId: 'intro', anchor: null };
}

function initRouting() {
  window.addEventListener('hashchange', () => routeHash());
  window.addEventListener('popstate', () => routeHash());
  ['nav-docs', 'nav-roadmap'].forEach(id => {
    const el = document.getElementById(id);
    if (!el) return;
    el.addEventListener('pointerenter', () => ensureDocsLoaded(), { once: true, passive: true });
    el.addEventListener('focus', () => ensureDocsLoaded(), { once: true, passive: true });
  });
  routeHash();
}

function routeHash(autoCloseSidebar = true) {
  const urlParams = new URLSearchParams(location.search);
  const queryDoc = (urlParams.get('doc') || urlParams.get('p') || '').trim();
  const rawHash = location.hash.replace('#', '').trim();
  const wantsSearch = rawHash === 'search' && !queryDoc;
  let target = wantsSearch ? '' : (rawHash || queryDoc);
  if (target === 'faq') target = 'home-faq';

  // If user navigated via #hash while a stale ?doc=... query was in the URL, strip ?doc=... cleanly
  if (wantsSearch || (rawHash && queryDoc)) {
    const cleanHash = wantsSearch ? '' : location.hash;
    history.replaceState(null, '', `${location.pathname}${cleanHash}`);
  }
  if (!wantsSearch) {
    if (document.getElementById('search-modal')?.classList.contains('show') && typeof closeSearchModalFn === 'function') {
      closeSearchModalFn();
    }
    if (document.getElementById('stage-lightbox')?.classList.contains('show') && typeof closeStageLightboxFn === 'function') {
      closeStageLightboxFn();
    }
  }

  const homeView = document.getElementById('view-home');
  const docsView = document.getElementById('view-docs');
  const allNavLinks = Array.from(document.querySelectorAll('#header-nav .nav-link'));
  const navHome = document.getElementById('nav-home');
  const navDocs = document.getElementById('nav-docs');
  const navRoadmap = document.getElementById('nav-roadmap');

  allNavLinks.forEach(n => n.classList.remove('active'));

  if (!target || target === 'home' || target.startsWith('home-')) {
    const wasHidden = homeView && homeView.style.display === 'none';
    if (homeView) {
      homeView.style.display = 'flex';
      if (wasHidden && !isReducedMotion()) {
        homeView.classList.remove('view-enter');
        void homeView.offsetWidth;
        homeView.classList.add('view-enter');
      }
    }
    if (docsView) {
      docsView.classList.add('is-hidden');
      docsView.classList.remove('drawer-only');
    }
    const sbEl = document.getElementById('docs-sidebar');
    if (sbEl) {
      sbEl.scrollTop = 0;
      sbEl.querySelectorAll('.sidebar-link.active').forEach(l => l.classList.remove('active'));
    }
    const activeHomeNav =
      target === 'home-preview' ? document.getElementById('nav-preview') :
      target === 'home-tryout' ? document.getElementById('nav-tryout') :
      target === 'home-arch' ? document.getElementById('nav-arch') :
      target === 'home-capabilities' ? document.getElementById('nav-capabilities') :
      target === 'home-gallery' ? document.getElementById('nav-gallery') :
      target === 'home-faq' ? document.getElementById('nav-faq') : navHome;
    if (activeHomeNav) activeHomeNav.classList.add('active');
    document.title = 'nyairo · 以虚拟世界为核心的 AI 个体框架';
    updateCanonicalUrl(null);
    updateLangSwitchLinks(null);
    requestAnimationFrame(() => layoutSyncFns.forEach(fn => fn()));
    if (typeof syncStageVideosFn === 'function') syncStageVideosFn();
    if (target.startsWith('home-')) {
      const sec = document.getElementById(target);
      if (sec) {
        if (sec.hasAttribute('data-reveal')) sec.classList.add('is-revealed');
        sec.querySelectorAll('[data-reveal], .reveal-cascade-item').forEach(el => el.classList.add('is-revealed'));
        sec.scrollIntoView({ behavior: preferredScrollBehavior() });
      }
    } else if (!wantsSearch) {
      window.scrollTo({ top: 0, behavior: 'instant' });
    }
    if (wantsSearch) {
      if (typeof openSearchModalFn === 'function') {
        requestAnimationFrame(() => openSearchModalFn());
      } else {
        pendingSearchOpen = true;
      }
    }
    return;
  }

  const wasDocsHidden = docsView && docsView.classList.contains('is-hidden');
  if (homeView) homeView.style.display = 'none';
  if (typeof syncStageVideosFn === 'function') syncStageVideosFn();
  if (docsView) {
    docsView.classList.remove('is-hidden', 'drawer-only');
    if (wasDocsHidden && !isReducedMotion()) {
      docsView.classList.remove('view-enter');
      void docsView.offsetWidth;
      docsView.classList.add('view-enter');
    }
  }

  const seq = ++docRouteSeq;
  if (typeof DOCS_CONTENT === 'undefined') {
    if (target === 'roadmap' || target.startsWith('rm-') ? navRoadmap : navDocs) {
      (target === 'roadmap' || target.startsWith('rm-') ? navRoadmap : navDocs).classList.add('active');
    }
    if (syncHeaderLampFn) requestAnimationFrame(syncHeaderLampFn);
    const container = document.getElementById('doc-container');
    if (container) {
      container.innerHTML = '<div class="doc-page-header"><h1 class="page-title">正在加载文档…</h1><p class="page-summary">正在从文档包载入章节内容，请稍候。</p></div>';
    }
    ensureDocsLoaded().then(loaded => {
      if (seq !== docRouteSeq || !loaded) return;
      const { docId, anchor } = resolveDocAndAnchor(target);
      allNavLinks.forEach(n => n.classList.remove('active'));
      if (docId === 'roadmap' && navRoadmap) {
        navRoadmap.classList.add('active');
      } else if (navDocs) {
        navDocs.classList.add('active');
      }
      if (syncHeaderLampFn) requestAnimationFrame(syncHeaderLampFn);
      loadDoc(docId, anchor, autoCloseSidebar);
    });
    return;
  }

  const { docId, anchor } = resolveDocAndAnchor(target);
  if (docId === 'roadmap' && navRoadmap) {
    navRoadmap.classList.add('active');
  } else if (navDocs) {
    navDocs.classList.add('active');
  }
  if (syncHeaderLampFn) requestAnimationFrame(syncHeaderLampFn);

  loadDoc(docId, anchor, autoCloseSidebar);
}

function updateCanonicalUrl(docId = null) {
  const link = document.getElementById('canonical-link') || document.querySelector('link[rel="canonical"]');
  if (!link) return;
  link.setAttribute('href', docId ? `https://nyairo.com/docs/${encodeURIComponent(docId)}/` : 'https://nyairo.com/');
}

function updateLangSwitchLinks(docId = null) {
  const enHref = docId ? `en/docs/#${encodeURIComponent(docId)}` : 'en/';
  const jaHref = docId ? `ja/docs/#${encodeURIComponent(docId)}` : 'ja/';
  document.querySelectorAll('#lang-menu a[lang="en"], .sidebar-mobile-chip[lang="en"]').forEach(el => {
    el.setAttribute('href', enHref);
  });
  document.querySelectorAll('#lang-menu a[lang="ja"], .sidebar-mobile-chip[lang="ja"]').forEach(el => {
    el.setAttribute('href', jaHref);
  });
}

let lastLoadedDocId = null;

function loadDoc(docId, anchor = null, autoCloseSidebar = true) {
  if (typeof DOCS_CONTENT === 'undefined') return;
  const targetId = DOCS_CONTENT[docId] ? docId : 'intro';
  const doc = DOCS_CONTENT[targetId];
  const docChanged = lastLoadedDocId !== null && lastLoadedDocId !== targetId;
  lastLoadedDocId = targetId;

  document.title = `${doc.title} · nyairo 文档`;
  updateCanonicalUrl(targetId);
  updateLangSwitchLinks(targetId);

  const sidebarContainer = document.getElementById('docs-sidebar');
  let activeSidebarLink = null;
  document.querySelectorAll('.sidebar-link').forEach(link => {
    const isAct = link.getAttribute('data-id') === targetId;
    link.classList.toggle('active', isAct);
    if (isAct) activeSidebarLink = link;
  });
  if (activeSidebarLink && sidebarContainer) {
    requestAnimationFrame(() => {
      const linkTop = activeSidebarLink.offsetTop;
      const linkBottom = linkTop + activeSidebarLink.offsetHeight;
      const viewTop = sidebarContainer.scrollTop;
      const viewBottom = viewTop + sidebarContainer.clientHeight;
      if (linkTop < viewTop + 24 || linkBottom > viewBottom - 24) {
        sidebarContainer.scrollTop = Math.max(
          0,
          linkTop - Math.floor(sidebarContainer.clientHeight / 2) + Math.floor(activeSidebarLink.offsetHeight / 2)
        );
      }
    });
  }

  let categoryName = '文档';
  if (typeof DOCS_TREE !== 'undefined') {
    for (const group of DOCS_TREE) {
      if (group.items.some(i => i.id === targetId)) {
        categoryName = group.category;
        break;
      }
    }
  }

  const tocItems = doc.toc || [];
  const plainLen = stripHtmlToPlain(doc.content || '').length;
  const readMins = Math.max(1, Math.round(plainLen / 380));
  const secCount = tocItems.length;
  const metaText = secCount > 0 ? `约 ${readMins} 分钟阅读 · ${secCount} 节` : `约 ${readMins} 分钟阅读`;

  const mobileTocHtml = tocItems.length > 1
    ? `<details class="mobile-toc-bar">
         <summary><span>本页目录（${tocItems.length} 节）</span><span>▾</span></summary>
         <ul class="mobile-toc-list">
           ${tocItems.map(item => `<li><a href="#${escapeHtml(item.id)}" data-mobile-toc="${escapeHtml(item.id)}">${escapeHtml(item.text)}</a></li>`).join('')}
         </ul>
       </details>`
    : '';

  const container = document.getElementById('doc-container');
  if (container) {
    container.innerHTML = `
      <header class="doc-page-header">
        <div class="doc-header-top">
          <div class="breadcrumbs">
            <a href="#home">首页</a>
            <span>/</span>
            <a href="#intro">文档</a>
            <span>/</span>
            <span class="crumb-cat">${escapeHtml(categoryName)}</span>
            <span>/</span>
            <span class="crumb-cur">${escapeHtml(doc.title)}</span>
          </div>
          <span class="doc-meta-pill">${metaText}</span>
        </div>

        <h1 class="page-title">${escapeHtml(doc.title)}</h1>
        ${doc.summary ? `<p class="page-summary">${escapeHtml(doc.summary)}</p>` : ''}
      </header>

      ${mobileTocHtml}

      <div class="markdown-body">
        ${doc.content}
      </div>

      <div class="page-pager" id="page-pager">
        ${renderPager(targetId)}
      </div>

      <div class="doc-community-bar">
        <span>遇到配置疑问或文档疏漏？</span>
        <div class="doc-community-links">
          <button type="button" class="doc-copy-qq" data-copy-qq="1126943805" title="点击复制官方 QQ 群号">
            <span>QQ 群 · 1126943805</span>
            <span class="doc-qq-status">复制</span>
          </button>
          <a href="https://t.me/nyairoai" target="_blank" rel="noopener noreferrer">Telegram @nyairoai ↗</a>
          <a href="https://github.com/L1AN929/nyairo/issues" target="_blank" rel="noopener noreferrer">GitHub Issues ↗</a>
        </div>
      </div>
    `;
    if (docChanged && !isReducedMotion()) {
      container.classList.remove('view-enter');
      void container.offsetWidth;
      container.classList.add('view-enter');
    }
  }

  renderTOC(tocItems, anchor);
  bindDocCopyButtons();
  bindDocHeadingAnchors();

  const sidebarEl = document.getElementById('docs-sidebar');
  if (autoCloseSidebar) {
    if (sidebarEl) sidebarEl.classList.remove('open');
    setMobileMenuState(false);
  }

  if (anchor) {
    requestAnimationFrame(() => {
      const targetEl = document.getElementById(anchor);
      if (targetEl) {
        targetEl.scrollIntoView({ block: 'start', behavior: preferredScrollBehavior() });
      } else {
        window.scrollTo({ top: 0, behavior: 'instant' });
      }
    });
  } else {
    window.scrollTo({ top: 0, behavior: 'instant' });
  }
}

function renderPager(currentId) {
  const flat = [];
  DOCS_TREE.forEach(g => g.items.forEach(i => flat.push(i)));
  const idx = flat.findIndex(i => i.id === currentId);
  const prev = idx > 0 ? flat[idx - 1] : null;
  const next = idx < flat.length - 1 ? flat[idx + 1] : null;

  const prevHtml = prev
    ? `<a href="#${escapeHtml(prev.id)}" class="pager-btn pager-prev"><span class="pager-dir">上一篇</span><span class="pager-title">← ${escapeHtml(prev.title)}</span></a>`
    : `<a href="#home" class="pager-btn pager-prev pager-home"><span class="pager-dir">返回站点</span><span class="pager-title">← nyairo 官网首页</span></a>`;
  const nextHtml = next
    ? `<a href="#${escapeHtml(next.id)}" class="pager-btn pager-next"><span class="pager-dir">下一篇</span><span class="pager-title">${escapeHtml(next.title)} →</span></a>`
    : `<a href="#intro" class="pager-btn pager-next pager-home"><span class="pager-dir">从头再读</span><span class="pager-title">项目介绍与核心能力 →</span></a>`;
  return prevHtml + nextHtml;
}

function renderTOC(tocList, initialAnchor = null) {
  if (activeTocCleanup) {
    activeTocCleanup();
    activeTocCleanup = null;
  }

  const tocListEl = document.getElementById('toc-list');
  const asideEl = tocListEl && tocListEl.closest('.docs-aside');
  if (!tocListEl) return;

  if (!tocList || tocList.length === 0) {
    tocListEl.classList.remove('has-rail');
    tocListEl.innerHTML = '';
    if (asideEl) asideEl.classList.add('is-empty');
    return;
  }
  if (asideEl) asideEl.classList.remove('is-empty');

  const initActiveId = (initialAnchor && tocList.some(it => it.id === initialAnchor))
    ? initialAnchor
    : tocList[0].id;

  tocListEl.innerHTML = `<li class="toc-active-rail" id="toc-active-rail" aria-hidden="true"></li>` + tocList.map(item => `
    <li class="toc-item">
      <a href="#${escapeHtml(item.id)}" class="toc-link${item.id === initActiveId ? ' active' : ''}" data-anchor="${escapeHtml(item.id)}">${escapeHtml(item.text)}</a>
    </li>
  `).join('');

  const railEl = document.getElementById('toc-active-rail');
  const links = Array.from(tocListEl.querySelectorAll('.toc-link'));
  const syncTocRail = () => {
    if (!railEl) return;
    const act = tocListEl.querySelector('.toc-link.active');
    if (!act || act.offsetHeight === 0) return;
    tocListEl.classList.add('has-rail');
    const padY = 4;
    railEl.style.height = `${Math.max(12, act.offsetHeight - padY * 2)}px`;
    railEl.style.transform = `translate3d(0, ${act.offsetTop + padY}px, 0)`;
  };
  requestAnimationFrame(syncTocRail);

  let clickLockId = initialAnchor && tocList.some(it => it.id === initialAnchor) ? initialAnchor : null;
  let clickLockUntil = clickLockId ? Date.now() + 750 : 0;

  links.forEach(link => {
    link.addEventListener('click', e => {
      e.preventDefault();
      const id = link.getAttribute('data-anchor');
      const el = document.getElementById(id);
      if (el) {
        clickLockId = id;
        clickLockUntil = Date.now() + 750;
        el.scrollIntoView({ behavior: preferredScrollBehavior(), block: 'start' });
        history.replaceState(null, '', `#${id}`);
        links.forEach(l => l.classList.toggle('active', l === link));
        syncTocRail();
      }
    });
  });

  const onScroll = () => {
    if (clickLockId && Date.now() < clickLockUntil) {
      return;
    }
    clickLockId = null;

    let activeId = tocList[0].id;
    const atBottom = (window.innerHeight + Math.ceil(window.scrollY)) >= (document.documentElement.scrollHeight - 20);
    if (atBottom) {
      activeId = tocList[tocList.length - 1].id;
    } else {
      for (const item of tocList) {
        const h = document.getElementById(item.id);
        if (h && h.getBoundingClientRect().top <= 118) {
          activeId = item.id;
        }
      }
    }
    links.forEach(l => l.classList.toggle('active', l.getAttribute('data-anchor') === activeId));
    syncTocRail();
  };
  window.addEventListener('scroll', onScroll, { passive: true });
  window.addEventListener('resize', syncTocRail, { passive: true });
  activeTocCleanup = () => {
    window.removeEventListener('scroll', onScroll);
    window.removeEventListener('resize', syncTocRail);
  };
}

function bindDocCopyButtons() {
  document.querySelectorAll('.code-block').forEach(block => {
    const langEl = block.querySelector('.code-header > span:first-child');
    const lang = (langEl?.textContent || '').trim().toLowerCase();
    if (lang === 'text' || lang === 'markdown' || lang === 'prompt') {
      block.classList.add('is-prose-code');
    }
  });

  document.querySelectorAll('.copy-btn').forEach(btn => {
    btn.addEventListener('click', async () => {
      const block = btn.closest('.code-block');
      const code = block && block.querySelector('code');
      if (!code) return;
      const orig = btn.textContent;
      const ok = await copyElementText(code);
      btn.textContent = ok ? '已复制 ✓' : '请按 Ctrl+C';
      if (ok) btn.classList.add('is-copied');
      setTimeout(() => {
        btn.textContent = orig;
        btn.classList.remove('is-copied');
      }, 2200);
    });
  });

  document.querySelectorAll('.doc-copy-qq').forEach(btn => {
    btn.addEventListener('click', async () => {
      const num = btn.getAttribute('data-copy-qq') || '1126943805';
      const st = btn.querySelector('.doc-qq-status');
      await writeClipboardText(num);
      btn.classList.add('is-copied');
      if (st) {
        st.textContent = '已复制 ✓';
        setTimeout(() => {
          st.textContent = '复制';
          btn.classList.remove('is-copied');
        }, 1800);
      } else {
        setTimeout(() => btn.classList.remove('is-copied'), 1800);
      }
    });
  });

  document.querySelectorAll('[data-mobile-toc]').forEach(link => {
    link.addEventListener('click', e => {
      e.preventDefault();
      const id = link.getAttribute('data-mobile-toc');
      const details = link.closest('details');
      if (details) details.open = false;
      const el = document.getElementById(id);
      if (el) {
        el.scrollIntoView({ behavior: preferredScrollBehavior(), block: 'start' });
        history.replaceState(null, '', `#${id}`);
      }
    });
  });
}

function bindDocHeadingAnchors() {
  const headings = document.querySelectorAll('#doc-container .markdown-body h2[id], #doc-container .markdown-body h3[id]');
  headings.forEach(h => {
    const id = h.getAttribute('id');
    if (!id || h.querySelector('.heading-anchor')) return;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'heading-anchor';
    btn.setAttribute('aria-label', '复制本小节直达链接');
    btn.setAttribute('title', '点击复制本节链接');
    btn.textContent = '#';
    btn.addEventListener('click', async () => {
      history.replaceState(null, '', `#${id}`);
      const shareUrl = `${location.origin}${location.pathname}#${id}`;
      await writeClipboardText(shareUrl);
      btn.textContent = '✓ 已复制';
      btn.classList.add('is-copied');
      setTimeout(() => {
        btn.textContent = '#';
        btn.classList.remove('is-copied');
      }, 1600);
    });
    h.appendChild(btn);
  });
}

/* ==========================================================================
   10. Magpie-Style Ctrl+K Command & Search Palette (Smooth Open & Close)
   ========================================================================== */
let SEARCH_INDEX = null;
let DOC_OUTLINES = {};

function stripHtmlToPlain(html) {
  if (!html) return '';
  return html
    .replace(/<script[\s\S]*?<\/script>/gi, ' ')
    .replace(/<style[\s\S]*?<\/style>/gi, ' ')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&amp;/g, '&')
    .replace(/\s+/g, ' ')
    .trim();
}

function buildSearchIndex() {
  if (SEARCH_INDEX && SEARCH_INDEX.length) return SEARCH_INDEX;
  if (typeof DOCS_CONTENT === 'undefined') return [];

  SEARCH_INDEX = [];
  DOC_OUTLINES = {};

  Object.entries(DOCS_CONTENT).forEach(([docKey, doc]) => {
    const docTitle = doc.title || docKey;
    const docCategory = doc.category || '文档';
    const summary = doc.summary || '';
    const rawHtml = doc.content || '';

    // Split content by <h2 id="..."> / <h3 id="..."> so matches link directly to sub-sections
    const headingRegex = /<h([23])[^>]*\bid=(?:\\*["'])([^"'\\]+)(?:\\*["'])[^>]*>([\s\S]*?)<\/h\1>/gi;
    const splits = [];
    let match;
    while ((match = headingRegex.exec(rawHtml)) !== null) {
      splits.push({
        index: match.index,
        endIndex: headingRegex.lastIndex,
        anchor: match[2],
        heading: stripHtmlToPlain(match[3])
      });
    }

    const leadPlain = splits.length
      ? stripHtmlToPlain(rawHtml.slice(0, splits[0].index))
      : stripHtmlToPlain(rawHtml);

    DOC_OUTLINES[docKey] = {
      title: docTitle,
      category: docCategory,
      summary,
      leadBody: leadPlain || summary,
      sections: splits.map(s => ({ anchor: s.anchor, heading: s.heading }))
    };

    if (!splits.length) {
      SEARCH_INDEX.push({
        docKey,
        anchor: docKey,
        title: docTitle,
        parentTitle: '',
        subTitle: '',
        category: docCategory,
        summary,
        body: `${summary} ${leadPlain}`.trim(),
        text: `${docTitle} ${summary} ${leadPlain}`
      });
      return;
    }

    // Intro text before first h2/h3
    SEARCH_INDEX.push({
      docKey,
      anchor: docKey,
      title: docTitle,
      parentTitle: '',
      subTitle: '',
      category: docCategory,
      summary,
      body: `${summary} ${leadPlain}`.trim(),
      text: `${docTitle} ${summary} ${leadPlain}`
    });

    splits.forEach((sp, i) => {
      const nextStart = i + 1 < splits.length ? splits[i + 1].index : rawHtml.length;
      const bodyPlain = stripHtmlToPlain(rawHtml.slice(sp.endIndex, nextStart));
      SEARCH_INDEX.push({
        docKey,
        anchor: sp.anchor,
        title: docTitle,
        parentTitle: docTitle,
        subTitle: sp.heading,
        category: docCategory,
        summary: bodyPlain.slice(0, 96) || summary,
        body: bodyPlain || summary,
        text: `${sp.heading} ${bodyPlain}`
      });
    });
  });

  return SEARCH_INDEX;
}

function formatHighlightSnippet(text, query) {
  if (!text) return '';
  const lower = text.toLowerCase();
  const q = query.toLowerCase();
  const idx = lower.indexOf(q);
  if (idx === -1) {
    return escapeHtml(text.slice(0, 76));
  }
  const start = Math.max(0, idx - 22);
  const end = Math.min(text.length, idx + query.length + 46);
  const prefix = start > 0 ? '…' : '';
  const suffix = end < text.length ? '…' : '';
  const before = escapeHtml(text.slice(start, idx));
  const hit = escapeHtml(text.slice(idx, idx + query.length));
  const after = escapeHtml(text.slice(idx + query.length, end));
  return `${prefix}${before}<mark class="search-hl">${hit}</mark>${after}${suffix}`;
}

function formatPreviewExcerpt(text, query, maxLen = 220) {
  if (!text) return '';
  const clean = String(text).trim();
  const q = String(query || '').trim().toLowerCase();
  if (!q) {
    return escapeHtml(clean.length > maxLen ? `${clean.slice(0, maxLen).trimEnd()}…` : clean);
  }
  const lower = clean.toLowerCase();
  const firstIdx = lower.indexOf(q);
  if (firstIdx === -1) {
    return escapeHtml(clean.length > maxLen ? `${clean.slice(0, maxLen).trimEnd()}…` : clean);
  }
  const start = Math.max(0, Math.min(firstIdx - 60, clean.length - maxLen));
  const end = Math.min(clean.length, start + maxLen);
  const slice = clean.slice(start, end);
  const sliceLower = slice.toLowerCase();
  let html = start > 0 ? '…' : '';
  let cursor = 0;
  while (cursor < slice.length) {
    const hitIdx = sliceLower.indexOf(q, cursor);
    if (hitIdx === -1) {
      html += escapeHtml(slice.slice(cursor));
      break;
    }
    if (hitIdx > cursor) {
      html += escapeHtml(slice.slice(cursor, hitIdx));
    }
    html += `<mark class="search-hl">${escapeHtml(slice.slice(hitIdx, hitIdx + q.length))}</mark>`;
    cursor = hitIdx + q.length;
  }
  if (end < clean.length) html += '…';
  return html;
}

function getSearchItemIcon(kind) {
  const paths = {
    download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line>',
    terminal: '<polyline points="4 17 10 11 4 5"></polyline><line x1="12" y1="19" x2="20" y2="19"></line>',
    theme: '<circle cx="12" cy="12" r="4"></circle><path d="M12 2v2"></path><path d="M12 20v2"></path><path d="m4.93 4.93 1.41 1.41"></path><path d="m17.66 17.66 1.41 1.41"></path><path d="M2 12h2"></path><path d="M20 12h2"></path><path d="m6.34 17.66-1.41 1.41"></path><path d="m19.07 4.93-1.41 1.41"></path>',
    play: '<circle cx="12" cy="12" r="10"></circle><polygon points="10 8 16 12 10 16 10 8"></polygon>',
    globe: '<circle cx="12" cy="12" r="10"></circle><line x1="2" y1="12" x2="22" y2="12"></line><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"></path>',
    section: '<line x1="4" y1="9" x2="20" y2="9"></line><line x1="4" y1="15" x2="20" y2="15"></line><line x1="10" y1="3" x2="8" y2="21"></line><line x1="16" y1="3" x2="14" y2="21"></line>',
    doc: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="8" y1="13" x2="16" y2="13"></line><line x1="8" y1="17" x2="13" y2="17"></line>'
  };
  const inner = paths[kind] || paths.doc;
  return `<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${inner}</svg>`;
}

function initCommandPalette() {
  const trigger = document.getElementById('search-trigger');
  const backdrop = document.getElementById('search-modal');
  const box = backdrop?.querySelector('.search-modal-box');
  const inputRow = backdrop?.querySelector('.search-modal-input-row');
  const input = document.getElementById('search-input');
  const resultsEl = document.getElementById('search-results');
  const closeBtn = document.getElementById('search-close');
  if (!trigger || !backdrop || !box || !input || !resultsEl) return;

  // Progressive DOM upgrade when older markup is present
  if (inputRow && !inputRow.querySelector('.search-input-icon')) {
    const leadSvg = inputRow.querySelector('svg');
    if (leadSvg) {
      const iconWrap = document.createElement('span');
      iconWrap.className = 'search-input-icon';
      iconWrap.setAttribute('aria-hidden', 'true');
      leadSvg.setAttribute('width', '17');
      leadSvg.setAttribute('height', '17');
      leadSvg.removeAttribute('style');
      inputRow.insertBefore(iconWrap, leadSvg);
      iconWrap.appendChild(leadSvg);
    }
  }

  let clearBtn = document.getElementById('search-clear');
  if (!clearBtn && inputRow) {
    clearBtn = document.createElement('button');
    clearBtn.type = 'button';
    clearBtn.id = 'search-clear';
    clearBtn.className = 'search-clear-btn';
    clearBtn.setAttribute('aria-label', '清空输入');
    clearBtn.title = '清空';
    clearBtn.tabIndex = -1;
    clearBtn.setAttribute('aria-hidden', 'true');
    clearBtn.innerHTML = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line></svg>';
    inputRow.insertBefore(clearBtn, closeBtn || null);
  }

  let bodyEl = document.getElementById('search-body');
  if (!bodyEl) {
    bodyEl = document.createElement('div');
    bodyEl.id = 'search-body';
    bodyEl.className = 'search-modal-body';
    resultsEl.parentNode.insertBefore(bodyEl, resultsEl);
    bodyEl.appendChild(resultsEl);
  }

  let previewEl = document.getElementById('search-preview');
  if (!previewEl) {
    previewEl = document.createElement('div');
    previewEl.id = 'search-preview';
    previewEl.className = 'search-modal-preview';
    previewEl.setAttribute('aria-live', 'polite');
    bodyEl.appendChild(previewEl);
  }

  let previewTopEl = document.getElementById('search-preview-top');
  let previewGoBtn = document.getElementById('search-preview-go');
  if (previewEl && (!previewTopEl || !previewGoBtn)) {
    previewEl.innerHTML = '<div class="sp-top" id="search-preview-top"></div><div class="sp-action-wrap"><button type="button" class="sp-action-btn" id="search-preview-go"></button></div>';
    previewTopEl = document.getElementById('search-preview-top');
    previewGoBtn = document.getElementById('search-preview-go');
  }

  let quickBar = document.getElementById('search-quick-bar');
  if (!quickBar) {
    quickBar = document.createElement('div');
    quickBar.id = 'search-quick-bar';
    quickBar.className = 'search-quick-bar';
    box.insertBefore(quickBar, bodyEl);
  }

  const hotTopics = [
    { label: 'Windows 安装', q: 'Windows' },
    { label: 'DeepSeek 密钥', q: 'DeepSeek' },
    { label: '本地 Ollama', q: 'Ollama' },
    { label: '随机小镇', q: '小镇' },
    { label: '接入微信', q: '微信' },
    { label: 'SOUL.md', q: 'SOUL.md' },
    { label: '备份与卸载', q: '卸载' }
  ];

  quickBar.innerHTML = `
    <div class="search-quick-chips has-glider" role="group" aria-label="热门搜索词">
      <span class="sqc-hover-pill" aria-hidden="true"></span>
      <span class="sqc-glider" aria-hidden="true"></span>
      <span class="search-quick-label">常搜：</span>
      ${hotTopics.map(t => `<button type="button" class="search-topic-chip" data-search-q="${escapeHtml(t.q)}">${escapeHtml(t.label)}</button>`).join('')}
    </div>
    <span id="search-count-pill" class="search-count-pill"></span>
  `;
  const quickChipsEl = quickBar.querySelector('.search-quick-chips');
  const sqcHoverPill = quickBar.querySelector('.sqc-hover-pill');
  const sqcGlider = quickBar.querySelector('.sqc-glider');
  const countPillEl = document.getElementById('search-count-pill');

  resultsEl.classList.add('has-sri-glider');
  const sriGlider = document.createElement('div');
  sriGlider.className = 'sri-glider';
  sriGlider.setAttribute('aria-hidden', 'true');

  let focusIdx = 0;
  let focusMoveDir = 0;
  let currentActions = [];
  let closeTimer = null;
  let lastSearchTrigger = null;
  let lastPtrX = -1;
  let lastPtrY = -1;
  let lastPreviewSig = '';
  let previewAnim = null;
  let cascadeAnims = [];
  let countAnim = null;

  const quickCommands = [
    {
      group: '快捷操作',
      icon: 'download',
      title: '下载 Windows 桌面客户端 (v1.1.0 · 6.3 MB)',
      summary: '直接获取 nyairo-1.1.0-setup.exe 安装包（免管理员权限）',
      detail: '双击即可完成的原生 Windows 图形桌面端，内置首次引导、SmartScreen 放行说明，以及与本机 AI 伙伴的日常聊天与出行面板。',
      metaPills: ['v1.1.0', '约 6.3 MB', '免管理员权限', 'Windows 10 / 11'],
      ctaLabel: '立即下载安装包 →',
      badge: '下载',
      run: () => {
        const a = document.createElement('a');
        a.href = 'downloads/nyairo-1.1.0-setup.exe';
        a.download = 'nyairo-1.1.0-setup.exe';
        document.body.appendChild(a);
        a.click();
        a.remove();
      }
    },
    {
      group: '快捷操作',
      icon: 'terminal',
      title: '复制 Linux / WSL 一键安装命令',
      summary: 'curl -fsSL https://nyairo.com/install.sh | bash',
      detail: '适合在 Linux、macOS 终端或 Windows WSL2 环境里一键安装与拉起 nyairo，自动检测常见依赖。',
      codePreview: 'curl -fsSL https://nyairo.com/install.sh | bash',
      metaPills: ['一键脚本', 'Linux / macOS / WSL2'],
      ctaLabel: '复制安装命令 →',
      badge: '复制',
      run: async () => {
        const ok = await writeClipboardText('curl -fsSL https://nyairo.com/install.sh | bash');
        showToast(ok ? '已复制 Linux / WSL 一键安装命令' : '复制受限，请前往下载区手动复制');
      }
    },
    {
      group: '快捷操作',
      icon: 'theme',
      title: '切换亮色 / 暗色界面主题',
      summary: '即时切换全站与实机展台的亮暗显示风格',
      detail: '在温柔浅奶白日间底色与深炭墨黑夜间模式之间切换，顶部 6 套配色也会自动跟随适配。',
      metaPills: ['浅色 · 柔奶白', '深色 · 深炭墨黑', '6 套配色联动'],
      ctaLabel: '切换显示风格 →',
      badge: '主题',
      run: () => {
        const cur = document.documentElement.getAttribute('data-theme') || 'light';
        switchTheme(cur === 'dark' ? 'light' : 'dark');
      }
    },
    {
      group: '快捷操作',
      icon: 'play',
      title: '前往 30 秒免安装试玩小橱窗',
      summary: '在网页端体验开窗听雨晕字、热茶放凉、买关东煮倒计时与日常自主拒绝',
      detail: '无需下载任何文件，直接在首页小橱窗里体验房间物件联动、真实路程计时、以及 AI 伙伴保有自己步调的日常回复。',
      metaPills: ['零安装', '浏览器直接体验', '约 30 秒'],
      ctaLabel: '前往在线试玩 →',
      badge: '试玩',
      href: '#home-tryout'
    },
    {
      group: '快捷操作',
      icon: 'globe',
      title: 'Switch to English Landing Page (/en/)',
      summary: '打开英文版静态首页，深浅主题自动同步',
      detail: '跳转到英文版官方网站首页，查看英文介绍、实机界面展示、30 秒试玩及英文文档中心。',
      metaPills: ['English', '/en/', '主题自动同步'],
      ctaLabel: '打开英文页面 →',
      badge: 'EN',
      run: () => {
        location.href = 'en/';
      }
    },
    {
      group: '快捷操作',
      icon: 'globe',
      title: '日本語ランディングページへ切り替え (/ja/)',
      summary: '打开日文版静态首页，深浅主题自动同步',
      detail: '跳转到日文版官方网站首页，查看日文介绍、实机画面、30 秒体验与全 25 篇日文文档。',
      metaPills: ['日本語', '/ja/', '主题自动同步'],
      ctaLabel: '打开日文页面 →',
      badge: 'JA',
      run: () => {
        location.href = 'ja/';
      }
    },
    {
      group: '常用文档',
      icon: 'doc',
      docKey: 'windows',
      title: '在 Windows 上安装（SmartScreen 放行与模型密钥图解）',
      summary: '图形化安装向导、蓝框放行示意与零基础 DeepSeek / Ollama 配置教程',
      ctaLabel: '打开此章节 →',
      badge: '文档',
      href: '#windows'
    },
    {
      group: '常用文档',
      icon: 'doc',
      docKey: 'desktop-guide',
      title: '桌面客户端使用指南',
      summary: '五大栏目用法、自由代词与 SOUL.md 保护、记忆细节及一键脱敏诊断包',
      ctaLabel: '打开此章节 →',
      badge: '桌面端',
      href: '#desktop-guide'
    },
    {
      group: '常用文档',
      icon: 'doc',
      docKey: 'world-editor',
      title: '地图编辑器、7 套小镇与全随机专属世界',
      summary: '免选模板一键生成专属小镇、离线修改房间与街道及导出分享说明',
      ctaLabel: '打开此章节 →',
      badge: '世界',
      href: '#world-editor'
    },
    {
      group: '常用文档',
      icon: 'section',
      docKey: 'changelog',
      title: 'v1.1.0 版本动态与更新说明',
      summary: '查看 v1.1.0 可信度全项修补、日常体验打磨、共享表情/指图提问/注入记忆查看与历史版本记录',
      ctaLabel: '跳至更新说明 →',
      badge: 'NEW',
      href: '#changelog-v1-1-0'
    },
    {
      group: '常用文档',
      icon: 'doc',
      docKey: 'weixin',
      title: '接入微信（扫码直连）',
      summary: '把虚拟个体连进手机微信，随时随地闲聊与查看出行状态',
      ctaLabel: '打开此章节 →',
      badge: '推荐',
      href: '#weixin'
    },
    {
      group: '常用文档',
      icon: 'doc',
      docKey: 'roadmap',
      title: '未来规划：四季节气演化与多桌面平台',
      summary: '查看跨季节街坊风物演化、macOS 原生桌面端及底层模型解耦规划',
      ctaLabel: '打开此章节 →',
      badge: '规划',
      href: '#roadmap'
    }
  ];

  function lockBodyScroll() {
    syncPageScrollLock(false);
  }

  function unlockBodyScroll(force = false) {
    syncPageScrollLock(force);
  }

  function jumpToHref(href) {
    closeModal(false, true);
    if (location.hash === href) {
      routeHash();
    } else {
      location.hash = href;
    }
  }

  function applyQuery(nextQuery) {
    focusMoveDir = 0;
    input.value = nextQuery;
    renderList(nextQuery, false);
    input.focus();
  }

  function updateCountPill(text) {
    if (!countPillEl) return;
    if (countPillEl.textContent === text) return;
    countPillEl.textContent = text;
    if (!isReducedMotion() && typeof countPillEl.animate === 'function') {
      if (countAnim) {
        try { countAnim.cancel(); } catch {}
      }
      countAnim = countPillEl.animate(
        [{ opacity: 0.45 }, { opacity: 1 }],
        { duration: 160, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' }
      );
    }
  }

  function syncQuickChipGlider(instant = false) {
    if (!quickChipsEl || !sqcGlider) return;
    const active = quickChipsEl.querySelector('.search-topic-chip.is-active');
    if (!active || !active.offsetWidth) {
      sqcGlider.style.opacity = '0';
      return;
    }
    const useInstant = instant || isReducedMotion();
    if (useInstant) sqcGlider.classList.add('is-instant');
    sqcGlider.style.width = `${active.offsetWidth}px`;
    sqcGlider.style.height = `${active.offsetHeight}px`;
    sqcGlider.style.transform = `translate3d(${active.offsetLeft}px, ${active.offsetTop}px, 0)`;
    sqcGlider.style.opacity = '1';
    if (useInstant) {
      void sqcGlider.offsetWidth;
      requestAnimationFrame(() => sqcGlider.classList.remove('is-instant'));
    }
  }

  function bindQuickChips() {
    quickBar.querySelectorAll('.search-topic-chip').forEach(btn => {
      btn.addEventListener('pointerenter', () => {
        if (!sqcHoverPill || !btn.offsetWidth) return;
        sqcHoverPill.style.width = `${btn.offsetWidth}px`;
        sqcHoverPill.style.height = `${btn.offsetHeight}px`;
        sqcHoverPill.style.transform = `translate3d(${btn.offsetLeft}px, ${btn.offsetTop}px, 0)`;
        sqcHoverPill.style.opacity = '1';
      });
      btn.addEventListener('click', () => {
        const nextQ = btn.getAttribute('data-search-q') || '';
        const curQ = input.value.trim();
        applyQuery(curQ.toLowerCase() === nextQ.toLowerCase() ? '' : nextQ);
      });
    });
    if (quickChipsEl) {
      quickChipsEl.addEventListener('pointerleave', () => {
        if (sqcHoverPill) sqcHoverPill.style.opacity = '0';
      });
    }
  }

  function syncQuickChipState(rawQuery) {
    const qLow = rawQuery.trim().toLowerCase();
    quickBar.querySelectorAll('.search-topic-chip').forEach(btn => {
      const chipQ = (btn.getAttribute('data-search-q') || '').toLowerCase();
      btn.classList.toggle('is-active', Boolean(qLow && chipQ === qLow));
    });
    if (clearBtn) {
      const hasText = rawQuery.length > 0;
      clearBtn.hidden = false;
      clearBtn.classList.toggle('is-visible', hasText);
      clearBtn.tabIndex = hasText ? 0 : -1;
      clearBtn.setAttribute('aria-hidden', String(!hasText));
    }
    syncQuickChipGlider(false);
  }

  function syncResultGlider(instant = false) {
    const active = resultsEl.querySelector('.search-result-item.is-focused');
    if (!active || !active.offsetHeight || !active.offsetWidth) {
      sriGlider.style.opacity = '0';
      return;
    }
    const useInstant = instant || isReducedMotion();
    if (useInstant) sriGlider.classList.add('is-instant');
    sriGlider.style.width = `${active.offsetWidth}px`;
    sriGlider.style.height = `${active.offsetHeight}px`;
    sriGlider.style.transform = `translate3d(${active.offsetLeft}px, ${active.offsetTop}px, 0)`;
    sriGlider.style.opacity = '1';
    if (useInstant) {
      void sriGlider.offsetWidth;
      requestAnimationFrame(() => sriGlider.classList.remove('is-instant'));
    }
  }

  function animateResultsCascade() {
    cascadeAnims.forEach(a => {
      try { a.cancel(); } catch {}
    });
    cascadeAnims = [];
    if (isReducedMotion()) return;
    const nodes = Array.from(resultsEl.querySelectorAll('.search-result-item')).slice(0, 8);
    nodes.forEach((el, i) => {
      if (typeof el.animate !== 'function') return;
      cascadeAnims.push(
        el.animate(
          [
            { opacity: 0.01, transform: 'translate3d(0, 5px, 0)' },
            { opacity: 1, transform: 'none' }
          ],
          {
            duration: 200,
            delay: i * 14,
            fill: 'backwards',
            easing: 'cubic-bezier(0.22, 1, 0.36, 1)'
          }
        )
      );
    });
  }

  function morphSearchBodyHeight(nextEmpty, mutateFn) {
    const wasEmpty = bodyEl.classList.contains('is-empty');
    if (wasEmpty === nextEmpty || isReducedMotion()) {
      mutateFn();
      return;
    }
    if (typeof bodyEl._morphCleanup === 'function') {
      bodyEl._morphCleanup();
    }
    const startH = bodyEl.offsetHeight;
    mutateFn();
    bodyEl.style.transition = 'none';
    bodyEl.style.height = '';
    const endH = bodyEl.offsetHeight;
    if (!startH || !endH || Math.abs(endH - startH) < 2) {
      bodyEl.style.transition = '';
      bodyEl.style.height = '';
      return;
    }
    bodyEl.style.height = `${startH}px`;
    void bodyEl.offsetHeight;
    bodyEl.style.transition = '';
    bodyEl.style.height = `${endH}px`;

    const done = e => {
      if (e && (e.target !== bodyEl || e.propertyName !== 'height')) return;
      bodyEl.style.height = '';
      bodyEl.removeEventListener('transitionend', done);
      bodyEl._morphCleanup = null;
    };
    bodyEl._morphCleanup = () => {
      bodyEl.removeEventListener('transitionend', done);
      bodyEl.style.transition = '';
      bodyEl.style.height = '';
      bodyEl._morphCleanup = null;
    };
    bodyEl.addEventListener('transitionend', done);
  }

  function renderPreview(rawQuery, animate = true) {
    if (!previewEl || !previewTopEl || !previewGoBtn) return;
    const item = currentActions[focusIdx];
    if (!item) {
      lastPreviewSig = '';
      return;
    }

    if (typeof DOCS_CONTENT !== 'undefined' && !Object.keys(DOC_OUTLINES).length) {
      buildSearchIndex();
    }

    const outline = item.docKey ? DOC_OUTLINES[item.docKey] : null;
    const qTrimLow = String(rawQuery || '').trim().toLowerCase();
    const sig = `${item.href || item.title}::${qTrimLow}::${outline ? 1 : 0}`;
    if (sig === lastPreviewSig) return;
    lastPreviewSig = sig;

    const curAnchor = item.href && item.href.startsWith('#') ? item.href.slice(1) : '';
    const kickerText = item.category || outline?.category || item.group || item.badge || '文档预览';
    const parentText = item.parentTitle ? item.parentTitle : '';
    const titleText = item.sectionTitle || item.title;
    const anchorBadge = item.href ? item.href : '';

    let excerptSource = item.body || item.detail || '';
    if (!excerptSource && outline) {
      const lead = outline.leadBody || outline.summary || '';
      if (qTrimLow && !lead.toLowerCase().includes(qTrimLow)) {
        const hitEntry = buildSearchIndex().find(
          e => e.docKey === item.docKey && e.body && e.body.toLowerCase().includes(qTrimLow)
        );
        excerptSource = hitEntry ? hitEntry.body : (item.summary || lead);
      } else {
        excerptSource = lead;
      }
    }
    if (!excerptSource) {
      excerptSource = item.summary || '';
    }
    const excerptHtml = formatPreviewExcerpt(excerptSource, rawQuery, 220);

    const codeHtml = item.codePreview
      ? `<div class="sp-code-box">${escapeHtml(item.codePreview)}</div>`
      : '';
    const pillsHtml = Array.isArray(item.metaPills) && item.metaPills.length
      ? `<div class="sp-meta-pills">${item.metaPills.map(p => `<span class="sp-meta-pill">${escapeHtml(p)}</span>`).join('')}</div>`
      : '';

    const subSections = outline && Array.isArray(outline.sections)
      ? outline.sections.filter(s => s.anchor && s.anchor !== curAnchor).slice(0, 3)
      : [];
    const outlineHtml = subSections.length ? `
      <div class="sp-outline-block">
        <div class="sp-outline-label">本章直达小节</div>
        <div class="sp-outline-chips">
          ${subSections.map(s => `<button type="button" class="sp-outline-chip" data-jump-href="#${escapeHtml(s.anchor)}" title="${escapeHtml(s.heading)}">${escapeHtml(s.heading)}</button>`).join('')}
        </div>
      </div>
    ` : '';

    const ctaText = item.ctaLabel || (item.sectionTitle ? '跳至该小节 →' : (item.href ? '打开此章节 →' : '立即执行 →'));

    previewTopEl.innerHTML = `
      <div class="sp-head-meta">
        <span class="sp-kicker">${escapeHtml(kickerText)}</span>
        ${anchorBadge ? `<span class="sp-anchor-tag">${escapeHtml(anchorBadge)}</span>` : ''}
      </div>
      ${parentText ? `<div class="sp-parent-doc">${escapeHtml(parentText)}</div>` : ''}
      <h3 class="sp-title">${escapeHtml(titleText)}</h3>
      <div class="sp-excerpt-card">
        <p class="sp-excerpt-text">${excerptHtml}</p>
        ${codeHtml}
        ${pillsHtml}
      </div>
      ${outlineHtml}
    `;
    previewTopEl.scrollTop = 0;
    previewGoBtn.textContent = ctaText;

    previewTopEl.querySelectorAll('.sp-outline-chip').forEach(chip => {
      chip.addEventListener('click', () => {
        const href = chip.getAttribute('data-jump-href');
        if (href) jumpToHref(href);
      });
    });

    if (animate && !isReducedMotion() && typeof previewTopEl.animate === 'function') {
      if (previewAnim) {
        try { previewAnim.cancel(); } catch {}
      }
      const dy = focusMoveDir > 0 ? 7 : (focusMoveDir < 0 ? -7 : 4);
      previewAnim = previewTopEl.animate(
        [
          { opacity: 0.28, transform: `translate3d(0, ${dy}px, 0)` },
          { opacity: 1, transform: 'none' }
        ],
        { duration: 205, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' }
      );
    }
  }

  function openModal() {
    if (closeTimer) {
      clearTimeout(closeTimer);
      closeTimer = null;
    }
    lastSearchTrigger = document.activeElement;
    lastPtrX = -1;
    lastPtrY = -1;
    focusMoveDir = 0;
    lastPreviewSig = '';
    if (typeof bodyEl._morphCleanup === 'function') bodyEl._morphCleanup();
    bodyEl.classList.remove('is-empty');
    bodyEl.style.height = '';
    lockBodyScroll();
    backdrop.classList.remove('is-closing');
    backdrop.classList.add('show');
    input.value = '';
    renderList('', false);
    requestAnimationFrame(() => {
      syncResultGlider(true);
      syncQuickChipGlider(true);
    });
    setTimeout(() => input.focus(), 30);
    ensureDocsLoaded().then(loaded => {
      if (loaded && backdrop.classList.contains('show')) {
        renderList(input.value, true);
      }
    });
  }

  function closeModal(restoreFocus = true, immediateUnlock = false) {
    if (!backdrop.classList.contains('show')) return;
    if (immediateUnlock) unlockBodyScroll(true);
    const finish = () => {
      unlockBodyScroll(false);
      if (restoreFocus && lastSearchTrigger && typeof lastSearchTrigger.focus === 'function') {
        lastSearchTrigger.focus();
      }
    };
    if (isReducedMotion()) {
      backdrop.classList.remove('show', 'is-closing');
      finish();
      return;
    }
    backdrop.classList.add('is-closing');
    if (immediateUnlock) unlockBodyScroll(true);
    closeTimer = setTimeout(() => {
      backdrop.classList.remove('show', 'is-closing');
      closeTimer = null;
      finish();
    }, 195);
  }

  function updateFocus(shouldScroll = true, animatePreview = true) {
    const nodes = Array.from(resultsEl.querySelectorAll('.search-result-item'));
    nodes.forEach((n, i) => {
      const active = i === focusIdx;
      n.classList.toggle('is-focused', active);
      if (active && shouldScroll) n.scrollIntoView({ block: 'nearest' });
    });
    syncResultGlider(false);
    renderPreview(input.value, animatePreview);
  }

  function executeItem(idx) {
    const item = currentActions[idx];
    if (!item) return;
    if (item.href) {
      jumpToHref(item.href);
    } else if (typeof item.run === 'function') {
      closeModal(true);
      item.run();
    }
  }

  function bindResultEvents() {
    resultsEl.querySelectorAll('.search-result-item').forEach(el => {
      el.addEventListener('pointermove', e => {
        if (e.clientX === lastPtrX && e.clientY === lastPtrY) return;
        const moved = lastPtrX < 0 ? true : (Math.abs(e.clientX - lastPtrX) + Math.abs(e.clientY - lastPtrY) >= 2);
        lastPtrX = e.clientX;
        lastPtrY = e.clientY;
        if (!moved) return;
        const idx = parseInt(el.getAttribute('data-cidx') || '0', 10);
        if (!Number.isNaN(idx) && idx !== focusIdx) {
          focusMoveDir = idx > focusIdx ? 1 : -1;
          focusIdx = idx;
          updateFocus(false, true);
        }
      });
      el.addEventListener('click', () => {
        const idx = parseInt(el.getAttribute('data-cidx') || '0', 10);
        executeItem(idx);
      });
    });
  }

  function renderResultItemHtml(item, idx, isQuery) {
    const titleHtml = isQuery && item.titleHtml ? item.titleHtml : escapeHtml(item.title);
    const summaryHtml = item.snippetHtml || escapeHtml(item.summary || '');
    const badgeClass = isQuery ? 'seg-chip seg-chip-muted' : 'seg-chip';
    return `
      <button type="button" class="search-result-item${idx === focusIdx ? ' is-focused' : ''}" data-cidx="${idx}">
        <span class="sri-icon" aria-hidden="true">${getSearchItemIcon(item.icon)}</span>
        <span class="sri-main">
          <span class="search-result-title">
            <span class="sri-title-text">${titleHtml}</span>
            <span class="${badgeClass}">${escapeHtml(item.badge || '前往')}</span>
          </span>
          <span class="search-result-summary">${summaryHtml}</span>
        </span>
      </button>
    `;
  }

  function renderList(rawQuery, preserveFocus = false) {
    const q = rawQuery.trim().toLowerCase();
    syncQuickChipState(rawQuery);
    currentActions = [];

    if (!q) {
      currentActions = quickCommands.slice();
      focusIdx = preserveFocus ? Math.min(Math.max(focusIdx, 0), Math.max(currentActions.length - 1, 0)) : 0;

      let lastGroup = '';
      let html = '';
      currentActions.forEach((cmd, idx) => {
        if (cmd.group !== lastGroup) {
          lastGroup = cmd.group;
          html += `<div class="cmd-group-title">${escapeHtml(lastGroup)}</div>`;
        }
        html += renderResultItemHtml(cmd, idx, false);
      });
      morphSearchBodyHeight(false, () => {
        bodyEl.classList.remove('is-empty');
        resultsEl.innerHTML = html;
        resultsEl.prepend(sriGlider);
      });
      if (!preserveFocus) resultsEl.scrollTop = 0;
      updateCountPill(`${currentActions.length} 项推荐入口`);
      bindResultEvents();
      syncResultGlider(true);
      if (!preserveFocus) animateResultsCascade();
      renderPreview('', !preserveFocus);
      return;
    }

    quickCommands.forEach(cmd => {
      if (cmd.title.toLowerCase().includes(q) || cmd.summary.toLowerCase().includes(q)) {
        currentActions.push({
          ...cmd,
          snippetHtml: formatHighlightSnippet(cmd.summary, rawQuery.trim())
        });
      }
    });

    const scored = [];
    buildSearchIndex().forEach(entry => {
      const titleLow = entry.title.toLowerCase();
      const subLow = entry.subTitle.toLowerCase();
      const textLow = entry.text.toLowerCase();
      let score = 0;
      if (subLow && subLow.includes(q)) score += 90;
      if (!entry.subTitle && titleLow.includes(q)) score += 100;
      if (textLow.includes(q)) score += 30;
      if (!score) return;

      const displayTitle = entry.subTitle ? `${entry.title} › ${entry.subTitle}` : entry.title;
      const snippetSource = (entry.body && entry.body.toLowerCase().includes(q)) ? entry.body : entry.text;
      scored.push({
        score,
        icon: entry.subTitle ? 'section' : 'doc',
        docKey: entry.docKey,
        category: entry.category,
        parentTitle: entry.parentTitle,
        sectionTitle: entry.subTitle,
        body: entry.body,
        summary: entry.summary,
        title: displayTitle,
        badge: entry.subTitle ? '小节' : '章节',
        href: `#${entry.anchor}`,
        snippetHtml: formatHighlightSnippet(snippetSource, rawQuery.trim())
      });
    });

    scored.sort((a, b) => b.score - a.score);
    const seenHrefs = new Set(currentActions.map(a => a.href).filter(Boolean));
    scored.slice(0, 20).forEach(item => {
      if (!seenHrefs.has(item.href)) {
        seenHrefs.add(item.href);
        currentActions.push(item);
      }
    });

    if (!currentActions.length) {
      lastPreviewSig = '';
      sriGlider.style.opacity = '0';
      morphSearchBodyHeight(true, () => {
        bodyEl.classList.add('is-empty');
        resultsEl.innerHTML = `
          <div class="search-empty-state">
            <span class="ses-icon" aria-hidden="true">${getSearchItemIcon('doc')}</span>
            <div class="ses-title">没有找到与「${escapeHtml(rawQuery)}」相关的内容</div>
            <div class="ses-sub">换个简短关键词试试，或者直接点下面的常见主题</div>
            <div class="ses-chips">
              ${hotTopics.slice(0, 5).map(t => `<button type="button" class="search-topic-chip" data-empty-q="${escapeHtml(t.q)}">${escapeHtml(t.label)}</button>`).join('')}
            </div>
            <button type="button" class="ses-reset-btn" id="search-empty-reset">清空搜索词</button>
          </div>
        `;
      });
      updateCountPill('0 条结果');
      resultsEl.querySelectorAll('[data-empty-q]').forEach(btn => {
        btn.addEventListener('click', () => applyQuery(btn.getAttribute('data-empty-q') || ''));
      });
      const resetBtn = document.getElementById('search-empty-reset');
      if (resetBtn) resetBtn.addEventListener('click', () => applyQuery(''));
      return;
    }

    focusIdx = preserveFocus ? Math.min(Math.max(focusIdx, 0), currentActions.length - 1) : 0;
    const listHtml = currentActions.map((item, idx) => renderResultItemHtml(item, idx, true)).join('');
    morphSearchBodyHeight(false, () => {
      bodyEl.classList.remove('is-empty');
      resultsEl.innerHTML = listHtml;
      resultsEl.prepend(sriGlider);
    });
    if (!preserveFocus) resultsEl.scrollTop = 0;
    updateCountPill(`找到 ${currentActions.length} 条结果`);
    bindResultEvents();
    syncResultGlider(true);
    if (!preserveFocus) animateResultsCascade();
    renderPreview(rawQuery, !preserveFocus);
  }

  bindQuickChips();
  if (previewGoBtn) previewGoBtn.addEventListener('click', () => executeItem(focusIdx));
  window.addEventListener('resize', () => {
    if (!backdrop.classList.contains('show')) return;
    syncResultGlider(true);
    syncQuickChipGlider(true);
  }, { passive: true });
  openSearchModalFn = openModal;
  closeSearchModalFn = () => closeModal(false, true);
  if (pendingSearchOpen) {
    pendingSearchOpen = false;
    requestAnimationFrame(openModal);
  }
  trigger.addEventListener('click', openModal);
  if (closeBtn) closeBtn.addEventListener('click', () => closeModal(true));
  if (clearBtn) clearBtn.addEventListener('click', () => applyQuery(''));
  backdrop.addEventListener('click', e => {
    if (e.target === backdrop) closeModal(true);
  });

  input.addEventListener('input', e => {
    focusMoveDir = 0;
    renderList(e.target.value, false);
  });

  window.addEventListener('keydown', e => {
    const lightboxOpen = document.getElementById('stage-lightbox')?.classList.contains('show');
    if (lightboxOpen) return;

    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
      e.preventDefault();
      backdrop.classList.contains('show') && !backdrop.classList.contains('is-closing') ? closeModal(true) : openModal();
      return;
    }
    if (
      e.key === '/' &&
      !e.ctrlKey && !e.metaKey && !e.altKey &&
      !backdrop.classList.contains('show') &&
      !isEditableTarget(e.target)
    ) {
      e.preventDefault();
      openModal();
      return;
    }
    if (!backdrop.classList.contains('show') || backdrop.classList.contains('is-closing')) return;

    if (e.key === 'Escape') {
      e.preventDefault();
      closeModal(true);
    } else if (e.key === 'Tab') {
      trapFocusInDialog(e, box);
    } else if (e.key === 'ArrowDown' && currentActions.length) {
      e.preventDefault();
      focusMoveDir = 1;
      focusIdx = (focusIdx + 1) % currentActions.length;
      updateFocus(true, true);
    } else if (e.key === 'ArrowUp' && currentActions.length) {
      e.preventDefault();
      focusMoveDir = -1;
      focusIdx = (focusIdx - 1 + currentActions.length) % currentActions.length;
      updateFocus(true, true);
    } else if (e.key === 'Enter' && !e.isComposing && e.target === input && currentActions.length) {
      e.preventDefault();
      executeItem(focusIdx);
    }
  });
}

/* ==========================================================================
   11. Mobile Sidebar Drawer
   ========================================================================== */
function setMobileMenuState(open) {
  const btn = document.getElementById('mobile-toggle');
  if (btn) {
    btn.setAttribute('aria-expanded', String(open));
    btn.setAttribute('aria-label', open ? '关闭导航与文档目录' : '打开导航与文档目录');
  }
  const backdrop = document.getElementById('sidebar-backdrop');
  if (backdrop) backdrop.classList.toggle('show', open);
  if (!open) {
    const docsView = document.getElementById('view-docs');
    if (docsView && docsView.classList.contains('drawer-only')) {
      setTimeout(() => {
        const sidebarEl = document.getElementById('docs-sidebar');
        if (sidebarEl && !sidebarEl.classList.contains('open')) {
          docsView.classList.remove('drawer-only');
        }
      }, 260);
    }
  }
}

function initMobileMenu() {
  const toggleBtn = document.getElementById('mobile-toggle');
  const sidebarEl = document.getElementById('docs-sidebar');
  const docsView = document.getElementById('view-docs');
  const backdrop = document.getElementById('sidebar-backdrop');
  if (!toggleBtn || !sidebarEl) return;

  const close = () => {
    sidebarEl.classList.remove('open');
    setMobileMenuState(false);
  };

  toggleBtn.addEventListener('click', e => {
    e.stopPropagation();
    const isOpening = !sidebarEl.classList.contains('open');
    if (isOpening) ensureDocsLoaded();
    if (isOpening && docsView && docsView.classList.contains('is-hidden')) {
      // Overlay mobile drawer above #view-home without navigating away from homepage
      docsView.classList.add('drawer-only');
      void sidebarEl.offsetWidth;
    }
    sidebarEl.classList.toggle('open', isOpening);
    setMobileMenuState(isOpening);
  });

  if (backdrop) backdrop.addEventListener('click', close);

  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && sidebarEl.classList.contains('open')) {
      close();
    }
  });
}

function initBackToTop() {
  const btn = document.getElementById('back-to-top');
  if (btn) {
    btn.addEventListener('click', () => {
      window.scrollTo({ top: 0, behavior: preferredScrollBehavior() });
    });
  }

  const skipBtn = document.getElementById('skip-to-main');
  if (skipBtn) {
    skipBtn.addEventListener('click', () => {
      const docsView = document.getElementById('view-docs');
      if (docsView && !docsView.classList.contains('is-hidden')) {
        const docEl = document.getElementById('doc-container');
        if (docEl) {
          docEl.setAttribute('tabindex', '-1');
          docEl.focus();
        }
      } else {
        const homeEl = document.getElementById('main-focus');
        if (homeEl) homeEl.focus();
      }
    });
  }
}

function isEditableTarget(el) {
  if (!el || !el.tagName) return false;
  const tag = el.tagName.toLowerCase();
  return tag === 'input' || tag === 'textarea' || tag === 'select' || !!el.isContentEditable;
}

/* ==========================================================================
   Utilities
   ========================================================================== */
function escapeHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function isReducedMotion() {
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

function preferredScrollBehavior() {
  return isReducedMotion() ? 'instant' : 'smooth';
}

async function writeClipboardText(text) {
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {}
  try {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand('copy');
    ta.remove();
    return ok;
  } catch {
    return false;
  }
}

async function copyElementText(el) {
  const ok = await writeClipboardText(el.textContent || '');
  if (!ok) {
    const range = document.createRange();
    range.selectNodeContents(el);
    const sel = window.getSelection();
    if (sel) {
      sel.removeAllRanges();
      sel.addRange(range);
    }
  }
  return ok;
}

function trapFocusInDialog(e, container) {
  const focusable = Array.from(
    container.querySelectorAll(
      'a[href], button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])'
    )
  ).filter(el => !el.hidden && el.offsetParent !== null);
  if (!focusable.length) return;
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  if (e.shiftKey && document.activeElement === first) {
    e.preventDefault();
    last.focus();
  } else if (!e.shiftKey && document.activeElement === last) {
    e.preventDefault();
    first.focus();
  }
}

let activeToastTimer = null;
function showToast(message) {
  let toast = document.getElementById('nyairo-site-toast');
  if (!toast) {
    toast = document.createElement('div');
    toast.id = 'nyairo-site-toast';
    toast.className = 'site-toast';
    toast.setAttribute('role', 'status');
    toast.setAttribute('aria-live', 'polite');
    document.body.appendChild(toast);
  }
  toast.textContent = message;
  toast.classList.add('is-visible');
  if (activeToastTimer) clearTimeout(activeToastTimer);
  activeToastTimer = setTimeout(() => {
    toast.classList.remove('is-visible');
  }, 2200);
}

/* ==========================================================================
   Weekly Sunday 14:00 (UTC+8) Release Countdown
   ========================================================================== */
function parseBjtDateMidnightShifted(dateStr) {
  if (!dateStr || typeof dateStr !== 'string') return null;
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(dateStr.trim());
  if (!m) return null;
  return Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
}

function computeWeeklyReleaseState(nowMs, releasedDateStr) {
  const BJT_OFFSET = 8 * 3600000;
  const DAY_MS = 86400000;
  const WEEK_MS = 7 * DAY_MS;
  const RELEASE_HOUR = 14;

  const bj = new Date(nowMs + BJT_OFFSET);
  const dow = bj.getUTCDay();
  const bjHour = bj.getUTCHours();
  const todayMidnightShifted = Date.UTC(bj.getUTCFullYear(), bj.getUTCMonth(), bj.getUTCDate());
  const daysToThisSun = dow === 0 ? 0 : 7 - dow;
  const thisSunMidnightShifted = todayMidnightShifted + daysToThisSun * DAY_MS;

  const relMidnightShifted = parseBjtDateMidnightShifted(releasedDateStr);
  const isReleasedToday = relMidnightShifted !== null && relMidnightShifted === todayMidnightShifted;
  // Weekday hotfixes keep counting down to the upcoming Sunday; only a Sunday build shifts target +7d.
  const isThisSundayReleased =
    relMidnightShifted !== null &&
    relMidnightShifted >= thisSunMidnightShifted;

  const targetMidnightShifted = isThisSundayReleased
    ? (thisSunMidnightShifted + WEEK_MS)
    : thisSunMidnightShifted;
  const isShippingWindow = !isThisSundayReleased && dow === 0 && bjHour >= RELEASE_HOUR;
  const mode = isReleasedToday ? 'released_today' : (isShippingWindow ? 'shipping' : 'countdown');
  const isReleaseDay = mode !== 'countdown';

  const targetShifted = targetMidnightShifted + RELEASE_HOUR * 3600000;
  const targetUtcMs = targetShifted - BJT_OFFSET;

  const remainingMs = isReleaseDay ? 0 : Math.max(0, targetUtcMs - nowMs);
  const totalSec = Math.floor(remainingMs / 1000);
  const days = Math.floor(totalSec / 86400);
  const hours = Math.floor((totalSec % 86400) / 3600);
  const mins = Math.floor((totalSec % 3600) / 60);
  const secs = totalSec % 60;

  const elapsedMs = isReleaseDay ? WEEK_MS : Math.max(0, Math.min(WEEK_MS, WEEK_MS - remainingMs));
  const progressPct = isReleaseDay ? 100 : Math.max(0, Math.min(100, (elapsedMs / WEEK_MS) * 100));
  const targetDate = new Date(targetShifted);

  return {
    mode,
    isReleaseDay,
    isReleasedToday,
    days,
    hours,
    mins,
    secs,
    progressPct,
    targetMonth: targetDate.getUTCMonth() + 1,
    targetDay: targetDate.getUTCDate()
  };
}

function initWeeklyReleaseCountdown() {
  const pill = document.getElementById('hero-release-pill');
  const pillLabel = document.getElementById('hero-release-label');
  const pillTimer = document.getElementById('hero-release-timer');
  const bar = document.getElementById('weekly-release-bar');
  const sub = document.getElementById('rcb-sub');
  const liveBadge = document.getElementById('rcb-live-badge');
  const daysEl = document.getElementById('rcb-days');
  const hoursEl = document.getElementById('rcb-hours');
  const minsEl = document.getElementById('rcb-mins');
  const secsEl = document.getElementById('rcb-secs');
  const fillEl = document.getElementById('rcb-fill');
  const progLabel = document.getElementById('rcb-progress-label');
  if (!pill && !bar) return;

  let latestVersion = (bar && bar.getAttribute('data-latest-version')) || '1.1.0';
  let releasedDate = (bar && bar.getAttribute('data-released-date')) || '2026-12-06';

  const pad2 = n => String(n).padStart(2, '0');
  let timerId = null;

  function render() {
    const s = computeWeeklyReleaseState(Date.now(), releasedDate);
    const verTag = `v${String(latestVersion || '1.1.0').replace(/^v+/i, '')}`;
    const hh = pad2(s.hours);
    const mm = pad2(s.mins);
    const ss = pad2(s.secs);

    if (pill) {
      pill.classList.toggle('is-release-day', s.isReleaseDay);
      if (pillLabel) {
        pillLabel.textContent = s.mode === 'released_today'
          ? '版本信息'
          : (s.mode === 'shipping' ? '周日发版日' : '每周日更新');
      }
      if (pillTimer) {
        pillTimer.textContent = s.mode === 'released_today'
          ? '版本信息'
          : (s.mode === 'shipping' ? '新版本发布中' : `${s.days}天 ${hh}:${mm}:${ss}`);
      }
    }

    if (bar) {
      bar.classList.toggle('is-release-day', s.isReleaseDay);
      if (liveBadge) {
        liveBadge.textContent = s.mode === 'released_today'
          ? `${verTag} 版本信息`
          : '今日发版 · 版本信息中';
      }
      if (sub) {
        sub.textContent = s.mode === 'released_today'
          ? `${verTag} 版本信息 · 下次预计更新 ${s.targetMonth}月${s.targetDay}日 14:00（北京时间）`
          : (s.mode === 'shipping'
            ? '今日发版日 · 新版本整理发布中，稍后刷新即可获取'
            : `下次预计更新 · ${s.targetMonth}月${s.targetDay}日 14:00（北京时间）`);
      }
      if (daysEl) daysEl.textContent = String(s.days);
      if (hoursEl) hoursEl.textContent = hh;
      if (minsEl) minsEl.textContent = mm;
      if (secsEl) secsEl.textContent = ss;
      if (fillEl) fillEl.style.width = `${s.progressPct.toFixed(1)}%`;
      if (progLabel) {
        progLabel.textContent = s.mode === 'released_today'
          ? '本周版本信息'
          : (s.mode === 'shipping'
            ? '本周打磨进度 · 100%（发版中）'
            : `本周打磨进度 · ${Math.round(s.progressPct)}%`);
      }
    }
  }

  function startTick() {
    if (timerId !== null) return;
    timerId = setInterval(render, 1000);
  }

  function stopTick() {
    if (timerId === null) return;
    clearInterval(timerId);
    timerId = null;
  }

  render();
  if (!document.hidden) startTick();
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) {
      stopTick();
    } else {
      render();
      startTick();
    }
  });

  if (typeof fetch === 'function') {
    fetch('downloads/latest.json', { cache: 'no-store' })
      .then(res => (res && res.ok ? res.json() : null))
      .then(data => {
        if (!data || typeof data.updated_at !== 'string') return;
        const cleanDate = data.updated_at.trim();
        if (!/^\d{4}-\d{2}-\d{2}$/.test(cleanDate)) return;
        if (!releasedDate || cleanDate >= releasedDate) {
          releasedDate = cleanDate;
          if (typeof data.version === 'string' && data.version.trim()) {
            latestVersion = data.version.trim();
          }
          render();
        }
      })
      .catch(() => {});
  }
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', bootstrap);
} else {
  bootstrap();
}
