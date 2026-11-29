/* ==========================================================================
   nyairo · Monochrome Manga Collage Hero (Variant B) & Streamlined Homepage
   - Shared trilingual production module (ZH / EN / JA)
   - Loads crisp compressed WebP ink plates (Light multiply / Dark inverted screen)
   ========================================================================== */
(function () {
  'use strict';

  const ASSET_VER = '20261125-v080-64';
  const BODY_CLS = document.body ? document.body.classList : null;
  const PATH_NAME = (window.location && window.location.pathname) || '/';
  const LANG_RAW = (document.documentElement.lang || 'zh-CN').toLowerCase();
  const LANG = (BODY_CLS && BODY_CLS.contains('ny-lang-ja')) || /^\/ja(\/|$)/i.test(PATH_NAME)
    ? 'ja'
    : ((BODY_CLS && BODY_CLS.contains('ny-lang-en')) || /^\/en(\/|$)/i.test(PATH_NAME)
      ? 'en'
      : (LANG_RAW.startsWith('ja') ? 'ja' : (LANG_RAW.startsWith('en') ? 'en' : 'zh')));
  const ART_BASE = LANG === 'zh' ? 'assets/collage' : '../assets/collage';

  const SHEETS = [
    {
      id: 'study',
      idx: '01',
      imgW: 640,
      imgH: 857,
      enTitle: "A Room of One's Own",
      swatch: true,
      anchorSide: 'br',
      jumpTarget: { zh: 'home-tryout', en: 'en-tryout', ja: 'ja-tryout' },
      compact: { l: 54.4, t: 10.5, w: 146, r: -2.4, s: 0.97, z: 3 },
      expanded: { l: 5.0, t: 6.5, w: 174, r: -1.1, s: 1.0, z: 10 },
      depth: { x: -7, y: -5 },
      stagger: 0.02
    },
    {
      id: 'coast',
      idx: '02',
      imgW: 640,
      imgH: 857,
      enTitle: 'Walkable Seaside Town',
      anchorSide: 'br',
      jumpTarget: { zh: 'home-preview', en: 'en-preview', ja: 'ja-preview' },
      stageScene: 2,
      stageWorld: 'nagiura',
      compact: { l: 62.0, t: 6.5, w: 156, r: -1.0, s: 0.97, z: 5 },
      expanded: { l: 18.6, t: 9.0, w: 186, r: 0.0, s: 1.0, z: 11 },
      depth: { x: 5, y: 4 },
      stagger: 0.04
    },
    {
      id: 'bookstore',
      idx: '03',
      imgW: 640,
      imgH: 857,
      enTitle: 'Twelve Living Shops',
      anchorSide: 'bl',
      jumpTarget: { zh: 'home-tryout', en: 'en-tryout', ja: 'ja-tryout' },
      compact: { l: 72.2, t: 7.0, w: 150, r: 1.4, s: 0.97, z: 6 },
      expanded: { l: 33.4, t: 4.5, w: 164, r: 0.7, s: 1.0, z: 12 },
      depth: { x: -5, y: 4 },
      stagger: 0.06
    },
    {
      id: 'centerpiece',
      idx: '04',
      imgW: 960,
      imgH: 717,
      enTitle: 'A Living World Beyond the Window',
      anchorSide: 'bl',
      jumpTarget: { zh: 'home-preview', en: 'en-preview', ja: 'ja-preview' },
      stageScene: 0,
      compact: { l: 60.4, t: 20.5, w: 304, r: 0.0, s: 0.98, z: 10 },
      expanded: { l: 45.8, t: 10.2, w: 314, r: 0.0, s: 1.0, z: 16 },
      depth: { x: 13, y: 9 },
      stagger: 0.00
    },
    {
      id: 'rain',
      idx: '05',
      imgW: 640,
      imgH: 857,
      enTitle: 'Rain Against the Pane',
      rightEdge: true,
      anchorSide: 'bl',
      jumpTarget: { zh: 'home-tryout', en: 'en-tryout', ja: 'ja-tryout' },
      compact: { l: 81.0, t: 10.8, w: 148, r: 1.8, s: 0.97, z: 7 },
      expanded: { l: 75.0, t: 5.0, w: 176, r: 0.5, s: 1.0, z: 13 },
      depth: { x: 9, y: 6 },
      stagger: 0.08
    },
    {
      id: 'onsen',
      idx: '06',
      imgW: 640,
      imgH: 640,
      enTitle: 'Seven Living Worlds',
      swatch: true,
      rightEdge: true,
      anchorSide: 'tl',
      jumpTarget: { zh: 'home-gallery', en: 'en-gallery', ja: 'ja-gallery' },
      compact: { l: 69.2, t: 37.5, w: 168, r: -1.4, s: 0.97, z: 8 },
      expanded: { l: 71.5, t: 45.5, w: 208, r: 0.0, s: 1.0, z: 14 },
      depth: { x: 14, y: 10 },
      stagger: 0.10
    },
    {
      id: 'trunk',
      idx: '07',
      imgW: 640,
      imgH: 640,
      enTitle: 'Lossless World Trunk',
      anchorSide: 'tl',
      jumpTarget: { zh: 'home-downloads', en: 'en-downloads', ja: 'ja-downloads' },
      compact: { l: 81.5, t: 36.5, w: 162, r: 2.0, s: 0.96, z: 9 },
      expanded: { l: 48.2, t: 62.8, w: 184, r: -0.6, s: 1.0, z: 15 },
      depth: { x: 8, y: 6 },
      stagger: 0.12
    }
  ];

  const I18N = {
    zh: {
      trackAria: 'nyairo 日漫线稿手账拼贴',
      dotsAria: '切换画片注脚',
      eyebrow: 'NAGIURA ARCHIVE · 07 PLATES',
      heading: '一间推窗见海的屋子，<br><span class="ny-collage-accent">一段自己走的时间。</span>',
      sub: '离开聊天窗口之后，属于 TA 的七个日常切面',
      heroCue: '向下滚动，摊开 TA 的七幕二次元日常',
      cueIdle: '向下滚动，摊开手账拼贴 ↓',
      cueInteractive: '点击任意画片或右下角编号，查看手账注脚',
      plates: {
        study: {
          alt: '黑白日漫线稿：海边木窗书房、白纱帘、灯塔、画本与茶杯',
          desc: '推窗见海的临海书房，每一盏灯与家具都按真实步程安放',
          jump: '去书房试玩台试试 →'
        },
        coast: {
          alt: '黑白日漫线稿：夏云与绣球花映衬的临海小镇石阶坡道',
          desc: '免选模板一键随机整座小镇，沿临海坡道按真实距离步行',
          jump: '查看临海街区实机图 →'
        },
        bookstore: {
          alt: '黑白日漫线稿：街角两层木质旧书店、条纹雨篷与打盹小猫',
          desc: '亮着暖灯的旧书店与咖啡角，12 类街坊小店错峰营业',
          jump: '试试步行出门逛小店 →'
        },
        centerpiece: {
          alt: '黑白日漫线稿：弯月下海湾小镇、堤岸栈桥与灯塔全景',
          desc: '离开聊天窗口后，属于 TA 的整座临海小镇仍在昼夜运转',
          jump: '观看桌面端实机演示 →'
        },
        rain: {
          alt: '黑白日漫线稿：挂着晴天娃娃的细雨木窗、热茶与绣球花瓣笔记',
          desc: '窗外微雨、桌茶渐凉，不想帮的杂活干脆说不也不记仇',
          jump: '试试推窗听雨与日常边界 →'
        },
        onsen: {
          alt: '黑白日漫线稿：弯月下山间温泉石阶小巷、旅馆檐廊与热气',
          desc: '临海凪浦、山间汤川、水车穗村与近郊栞泽，随时热切换风貌',
          jump: '浏览 7 套内置小镇风貌 →'
        },
        trunk: {
          alt: '黑白日漫线稿：海景露台上装着地图、手账、油灯与灯塔雪球的手提箱',
          desc: '所有记忆与整座专属小镇无损装进离线旅行箱，随时打包带走',
          jump: '查看安装包与本机数据说明 →'
        }
      }
    },
    en: {
      trackAria: 'nyairo Inked Archival Collage Exhibition',
      dotsAria: 'Select chapter note',
      eyebrow: 'NAGIURA ARCHIVE · 07 PLATES',
      heading: 'A room looking out to sea,<br><span class="ny-collage-accent">and time that walks on its own.</span>',
      sub: 'Seven everyday glimpses after you close the chat window.',
      heroCue: 'Scroll down to unfold seven inked scenes of their day',
      cueIdle: 'Scroll to unfold the 7 plates ↓',
      cueInteractive: 'Click any plate or chapter number to read its note',
      plates: {
        study: {
          alt: 'Black-and-white manga line art: seaside wooden study room with lamp, open sketchbook, tea mug, and distant lighthouse',
          desc: 'A seaside study where every lamp, shelf, and doorway sits on real step distances.',
          jump: 'Try in live study sandbox →'
        },
        coast: {
          alt: 'Black-and-white manga line art: seaside stone steps lined with hydrangeas overlooking harbor boats and cumulus clouds',
          desc: 'Generate a procedural town in one click and walk its coastal slopes on real road timers.',
          jump: 'View coastal town map →'
        },
        bookstore: {
          alt: 'Black-and-white manga line art: two-story corner secondhand bookstore with striped awning and sleeping cat',
          desc: 'Warm-lit secondhand bookstores and corner cafes across 12 staggered-hour shop archetypes.',
          jump: 'Try walking out to a shop →'
        },
        centerpiece: {
          alt: 'Black-and-white manga line art: crescent moon panorama of a seaside harbor town, pier, anchored boats, and cape lighthouse',
          desc: 'Even after you close the chat window, their seaside town keeps turning through day and night.',
          jump: 'Watch live desktop demo →'
        },
        rain: {
          alt: 'Black-and-white manga line art: rainy wooden window with smiling teru-teru-bozu charm, hot tea mug, and notebook',
          desc: 'Rain on the window, cooling tea on the desk — and an honest right to say no without grudges.',
          jump: 'Test rain window & boundaries →'
        },
        onsen: {
          alt: 'Black-and-white manga line art: curved mountain hot-spring stone alley with ryokan eaves, lanterns, and rising steam',
          desc: 'Coastal Nagiura, hot-spring Onsawa, rural Inobe, and suburban Wakaba — switch worlds anytime.',
          jump: 'Explore all 7 built-in worlds →'
        },
        trunk: {
          alt: 'Black-and-white manga line art: open travel trunk on a seaside balcony holding map scrolls, journals, lantern, and lighthouse snowglobe',
          desc: 'Pack every local memory and the entire town into an offline .nyairo-suitcase.zip anytime.',
          jump: 'Get installer & local data guide →'
        }
      }
    },
    ja: {
      trackAria: 'nyairo モノクロ線画ギャラリー',
      dotsAria: '注釈プレートを切り替え',
      eyebrow: 'NAGIURA ARCHIVE · 07 PLATES',
      heading: '海を望むひとつの部屋と、<br><span class="ny-collage-accent">みずから流れる時間。</span>',
      sub: 'ウィンドウを閉じたあとに続く、七つの暮らしの断片',
      heroCue: '下にスクロールして、七つの線画シーンをひらく',
      cueIdle: 'スクロールして 7 枚の線画をひらく ↓',
      cueInteractive: '任意の絵または右下の番号をクリックして注釈を見る',
      plates: {
        study: {
          alt: 'モノクロ漫画線画：海と灯台を望む木枠窓の書斎、ランプ、開いたノート、湯気の立つマグカップ',
          desc: '海が見える書斎。ランプも家具も、確かな歩幅と距離のなかに置かれています。',
          jump: '書斎の体験台で試す →'
        },
        coast: {
          alt: 'モノクロ漫画線画：紫陽花と入道雲を望む港町の石段の坂道',
          desc: 'テンプレート不要で街を丸ごと生成。海沿いの石段を実際の道路距離で歩きます。',
          jump: '海辺の街マップを見る →'
        },
        bookstore: {
          alt: 'モノクロ漫画線画：角地の木造古書店と丸まって眠る猫',
          desc: '古書店や喫茶店など 12 業種の店が、それぞれの営業時間で静かに灯りをともします。',
          jump: 'お店へ歩く体験を試す →'
        },
        centerpiece: {
          alt: 'モノクロ漫画線画：三日月と灯台が見守る海辺の港町全景、桟橋と小舟',
          desc: 'ウィンドウを閉じたあとも、海辺の街では昼と夜のリズムが静かに流れ続けます。',
          jump: 'デスクトップ実機デモを見る →'
        },
        rain: {
          alt: 'モノクロ漫画線画：てるてる坊主が揺れる雨の窓辺、湯気の立つお茶と開いた手帳',
          desc: '雨音と冷めていくお茶。気の乗らない頼みごとは、気まずさを残さず素直に断れます。',
          jump: '雨窓と日常の境界線を試す →'
        },
        onsen: {
          alt: 'モノクロ漫画線画：三日月の下で湯けむりが立ちのぼる山あいの温泉街と石段の路地',
          desc: '海辺の凪浦、温泉街の湯川、水車の穂村、街角の栞沢——暮らしの舞台はいつでも切り替え可能。',
          jump: '7つの内蔵ワールドを見る →'
        },
        trunk: {
          alt: 'モノクロ漫画線画：海辺のテラスに開かれた旅行トランク、地図の巻物、手帖、ランタンと灯台のスノードーム',
          desc: 'すべてのローカル記憶と街ごとオフラインの旅行鞄に収め、いつでも無劣化で持ち出せます。',
          jump: '導入とデータ持ち出し案内へ →'
        }
      }
    }
  };

  const EDGES = [
    { from: 'study', to: 'coast', fromPin: 'br', toPin: 'tl', dotted: false },
    { from: 'coast', to: 'bookstore', fromPin: 'tr', toPin: 'bl', dotted: true },
    { from: 'coast', to: 'centerpiece', fromPin: 'br', toPin: 'tl', dotted: false },
    { from: 'bookstore', to: 'centerpiece', fromPin: 'br', toPin: 'tc', dotted: true },
    { from: 'centerpiece', to: 'rain', fromPin: 'tr', toPin: 'bl', dotted: false },
    { from: 'centerpiece', to: 'onsen', fromPin: 'br', toPin: 'tl', dotted: false },
    { from: 'centerpiece', to: 'trunk', fromPin: 'br', toPin: 'tr', dotted: true },
    { from: 'trunk', to: 'onsen', fromPin: 'tr', toPin: 'bl', dotted: false }
  ];

  function createSvgEl(tag, attrs) {
    const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        el.setAttribute(k, String(v));
      }
    }
    return el;
  }

  function clamp(v, min, max) {
    return v < min ? min : (v > max ? max : v);
  }

  function lerp(a, b, t) {
    return a + (b - a) * t;
  }

  function easeInOutCubic(t) {
    return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
  }

  function easeSmoothSpread(t) {
    const outCubic = 1 - Math.pow(1 - t, 2.6);
    return 0.45 * outCubic + 0.55 * easeInOutCubic(t);
  }

  function getHomeRoot() {
    return document.getElementById('view-home') || document.querySelector('main.home-view');
  }

  function mountHeroCollage() {
    const t = I18N[LANG];
    const homeView = getHomeRoot();
    const homeContainer = homeView ? homeView.querySelector('.home-container') : null;
    const heroSection = homeContainer ? homeContainer.querySelector('.hero-section, .ja-hero') : null;
    if (!homeView || !homeContainer || !heroSection) return;
    if (document.getElementById('ny-collage-track')) return;

    document.body.classList.add('ny-variant-topright', 'ny-style-ink');

    const track = document.createElement('section');
    track.id = 'ny-collage-track';
    track.className = 'is-hero-topright';
    track.setAttribute('aria-label', t.trackAria);

    const sticky = document.createElement('div');
    sticky.className = 'ny-collage-sticky';

    const paper = document.createElement('div');
    paper.className = 'ny-collage-paper-grain';
    paper.setAttribute('aria-hidden', 'true');

    const grid = document.createElement('div');
    grid.className = 'ny-collage-grid';
    grid.setAttribute('aria-hidden', 'true');

    const canvas = document.createElement('div');
    canvas.className = 'ny-collage-canvas';

    const svg = createSvgEl('svg', {
      class: 'ny-collage-svg',
      'aria-hidden': 'true'
    });

    const frame = document.createElement('div');
    frame.className = 'ny-collage-frame';
    frame.setAttribute('aria-hidden', 'true');
    ['tl', 'tr', 'bl', 'br'].forEach(pos => {
      const h = document.createElement('span');
      h.className = `ny-frame-handle ${pos}`;
      frame.appendChild(h);
    });

    const sheetsLayer = document.createElement('div');
    sheetsLayer.className = 'ny-sheets-layer';

    const dotsBar = document.createElement('div');
    dotsBar.className = 'ny-collage-dots';
    dotsBar.setAttribute('role', 'group');
    dotsBar.setAttribute('aria-label', t.dotsAria);

    const dotGlider = document.createElement('span');
    dotGlider.className = 'ny-dot-glider';
    dotGlider.setAttribute('aria-hidden', 'true');
    dotsBar.appendChild(dotGlider);

    const sheetEls = {};
    const artEls = {};
    const jumpEls = {};
    const dotEls = {};

    SHEETS.forEach((meta, idx) => {
      const plateCopy = t.plates[meta.id] || { alt: '', desc: '', jump: '' };
      const targetId = (meta.jumpTarget && meta.jumpTarget[LANG]) || 'home-preview';
      const el = document.createElement('div');
      let cls = 'ny-sheet';
      if (meta.rightEdge) cls += ' is-right-edge';
      el.className = cls;
      el.setAttribute('data-sheet', meta.id);

      el.style.setProperty('--depth-x', `${meta.depth.x}px`);
      el.style.setProperty('--depth-y', `${meta.depth.y}px`);

      if (meta.swatch) {
        const sw = document.createElement('div');
        sw.className = 'ny-sheet-swatch';
        sw.setAttribute('aria-hidden', 'true');
        el.appendChild(sw);
      }

      const art = document.createElement('div');
      art.className = 'ny-sheet-art';
      art.setAttribute('tabindex', '0');
      art.setAttribute('role', 'button');
      art.setAttribute('aria-pressed', 'false');
      art.setAttribute('aria-label', `${meta.enTitle} · ${plateCopy.desc}`);

      const outline = document.createElement('span');
      outline.className = 'ny-sheet-outline';
      outline.setAttribute('aria-hidden', 'true');
      art.appendChild(outline);

      ['tl', 'tr', 'bl', 'br'].forEach(pos => {
        const h = document.createElement('span');
        h.className = `ny-sheet-handle ${pos}`;
        h.setAttribute('aria-hidden', 'true');
        art.appendChild(h);
      });

      const img = document.createElement('img');
      img.src = `${ART_BASE}/${meta.id}.webp?v=${ASSET_VER}`;
      img.alt = plateCopy.alt;
      img.width = meta.imgW;
      img.height = meta.imgH;
      img.loading = 'eager';
      img.decoding = 'sync';
      art.appendChild(img);
      el.appendChild(art);

      const cap = document.createElement('div');
      cap.className = 'ny-sheet-caption';
      const titleSpan = document.createElement('span');
      titleSpan.className = 'ny-cap-en';
      titleSpan.textContent = meta.enTitle;
      const descSpan = document.createElement('span');
      descSpan.className = 'ny-cap-zh';
      descSpan.textContent = plateCopy.desc;
      cap.appendChild(titleSpan);
      cap.appendChild(descSpan);

      const jumpLink = document.createElement('a');
      jumpLink.className = 'ny-cap-jump';
      jumpLink.href = `#${targetId}`;
      jumpLink.textContent = plateCopy.jump;
      jumpLink.tabIndex = -1;
      jumpLink.addEventListener('click', e => {
        if (meta.id === 'onsen') return;
        e.preventDefault();
        e.stopPropagation();
        if (typeof meta.stageScene === 'number') {
          const segBtn = document.querySelector(`#stage-seg .seg-btn[data-scene="${meta.stageScene}"]`);
          if (segBtn) segBtn.click();
        }
        if (meta.stageWorld) {
          const worldPill = document.querySelector(`#stage-world-bar .stage-world-pill[data-world="${meta.stageWorld}"]`);
          if (worldPill) worldPill.click();
        }
        const targetEl = document.getElementById(targetId);
        if (targetEl) {
          const headerOffset = LANG === 'zh' ? 76 : 74;
          const top = Math.max(0, targetEl.getBoundingClientRect().top + window.scrollY - headerOffset);
          window.scrollTo({ top, behavior: 'smooth' });
        }
      });
      cap.appendChild(jumpLink);
      el.appendChild(cap);

      sheetsLayer.appendChild(el);
      sheetEls[meta.id] = el;
      artEls[meta.id] = art;
      jumpEls[meta.id] = jumpLink;

      const dotBtn = document.createElement('button');
      dotBtn.type = 'button';
      dotBtn.className = 'ny-dot-btn';
      dotBtn.textContent = meta.idx;
      dotBtn.setAttribute('data-target-sheet', meta.id);
      dotBtn.setAttribute('data-sheet-index', String(idx));
      dotBtn.title = meta.enTitle;
      dotsBar.appendChild(dotBtn);
      dotEls[meta.id] = dotBtn;
    });

    const edgeRecords = [];
    const anchorSquares = [];

    EDGES.forEach(edge => {
      const line = createSvgEl('path', {
        class: 'ny-edge-line' + (edge.dotted ? ' is-dotted' : '')
      });
      svg.appendChild(line);
      edgeRecords.push({ ...edge, el: line });
    });

    SHEETS.forEach(meta => {
      const sq = createSvgEl('rect', {
        class: 'ny-edge-anchor',
        width: '7',
        height: '7',
        rx: '3.5',
        ry: '3.5',
        'data-anchor-sheet': meta.id
      });
      svg.appendChild(sq);
      anchorSquares.push({ meta, el: sq });
    });

    const lockup = document.createElement('div');
    lockup.className = 'ny-collage-lockup';
    lockup.innerHTML = [
      `<span class="ny-collage-eyebrow">${t.eyebrow}</span>`,
      `<h2 class="ny-collage-heading">${t.heading}</h2>`,
      `<p class="ny-collage-sub">${t.sub}</p>`,
      `<span class="ny-collage-cue"><span class="ny-collage-cue-dot" aria-hidden="true"></span><span id="ny-collage-cue-text">${t.cueIdle}</span></span>`
    ].join('');
    const cueText = lockup.querySelector('#ny-collage-cue-text');

    canvas.appendChild(svg);
    canvas.appendChild(frame);
    canvas.appendChild(sheetsLayer);
    canvas.appendChild(lockup);
    canvas.appendChild(dotsBar);

    const heroOverlay = document.createElement('div');
    heroOverlay.className = 'ny-hero-overlay';

    let heroCopyStage = heroSection.querySelector('#hero-copy-stage');
    if (heroCopyStage) {
      const specRail = heroCopyStage.querySelector('.hero-spec-rail');
      heroOverlay.appendChild(heroCopyStage);
      if (specRail) heroOverlay.appendChild(specRail);
    } else {
      heroCopyStage = document.createElement('div');
      heroCopyStage.className = 'hero-copy-stage';
      heroCopyStage.id = 'hero-copy-stage';
      const specRail = heroSection.querySelector('.hero-spec-rail');
      Array.from(heroSection.children).forEach(child => {
        if (child !== specRail) {
          heroCopyStage.appendChild(child);
        }
      });
      heroOverlay.appendChild(heroCopyStage);
      if (specRail) heroOverlay.appendChild(specRail);
    }

    const heroSpecRail = heroOverlay.querySelector('.hero-spec-rail');
    const scrollCue = document.createElement('button');
    scrollCue.type = 'button';
    scrollCue.id = 'ny-hero-scroll-cue';
    scrollCue.className = 'ny-hero-scroll-cue';
    const cueArrow = document.createElement('span');
    cueArrow.className = 'ny-hero-scroll-arrow';
    cueArrow.setAttribute('aria-hidden', 'true');
    cueArrow.textContent = '↓';
    const cueSpan = document.createElement('span');
    cueSpan.textContent = t.heroCue;
    scrollCue.appendChild(cueArrow);
    scrollCue.appendChild(cueSpan);
    scrollCue.addEventListener('click', () => {
      const targetTop = track.getBoundingClientRect().top + window.scrollY + Math.max(0, track.offsetHeight - sticky.offsetHeight);
      window.scrollTo({ top: Math.round(targetTop * 0.95), behavior: 'smooth' });
    });
    heroOverlay.appendChild(scrollCue);

    sticky.appendChild(paper);
    sticky.appendChild(grid);
    sticky.appendChild(heroOverlay);
    sticky.appendChild(canvas);
    track.appendChild(sticky);
    heroSection.replaceWith(track);

    let activeSheetId = null;
    let userPicked = false;
    let targetPx = 0;
    let targetPy = 0;
    let curPx = 0;
    let curPy = 0;
    let pointerRafId = null;
    let scrollRafId = null;
    let mobileScrollRafId = null;
    let appliedScaleW = 0;
    let smoothP = null;
    let lastScrollTs = 0;

    function scrollMobileCardToCenter(id) {
      const card = sheetEls[id];
      if (!card || window.innerWidth > 900) return;
      const targetLeft = Math.max(0, card.offsetLeft - (sheetsLayer.clientWidth - card.offsetWidth) * 0.5);
      sheetsLayer.scrollTo({ left: targetLeft, behavior: 'smooth' });
    }

    function syncDotGlider() {
      const btn = activeSheetId ? dotEls[activeSheetId] : null;
      if (!btn || !btn.offsetWidth) {
        dotGlider.style.opacity = '0';
        dotsBar.classList.remove('has-dot-glider');
        return;
      }
      dotsBar.classList.add('has-dot-glider');
      dotGlider.style.width = `${btn.offsetWidth}px`;
      dotGlider.style.transform = `translate3d(${btn.offsetLeft}px, 0, 0)`;
      dotGlider.style.opacity = '1';
    }

    function setActiveSheet(id, isUserAction, forceSelect) {
      const wasUserPicked = userPicked;
      if (isUserAction) userPicked = true;
      activeSheetId = (!forceSelect && activeSheetId === id && isUserAction && wasUserPicked) ? null : id;
      const isMobileNow = window.innerWidth <= 900;

      Object.entries(sheetEls).forEach(([sid, node]) => {
        const on = sid === activeSheetId;
        node.classList.toggle('is-active', on);
      });
      Object.entries(artEls).forEach(([sid, artNode]) => {
        artNode.setAttribute('aria-pressed', String(sid === activeSheetId));
      });
      Object.entries(jumpEls).forEach(([sid, jumpNode]) => {
        jumpNode.tabIndex = (sid === activeSheetId || isMobileNow) ? 0 : -1;
      });
      Object.entries(dotEls).forEach(([sid, btn]) => {
        btn.classList.toggle('is-active', sid === activeSheetId);
      });
      edgeRecords.forEach(rec => {
        const hit = !!activeSheetId && (rec.from === activeSheetId || rec.to === activeSheetId);
        rec.el.classList.toggle('is-highlighted', hit);
      });
      syncDotGlider();
    }

    SHEETS.forEach((meta, idx) => {
      const artNode = artEls[meta.id];
      if (!artNode) return;
      artNode.addEventListener('click', () => {
        if (window.innerWidth > 900 && !sticky.classList.contains('is-interactive')) return;
        setActiveSheet(meta.id, true, false);
        if (window.innerWidth <= 900) scrollMobileCardToCenter(meta.id);
      });
      artNode.addEventListener('keydown', e => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          if (window.innerWidth > 900 && !sticky.classList.contains('is-interactive')) return;
          setActiveSheet(meta.id, true, false);
          if (window.innerWidth <= 900) scrollMobileCardToCenter(meta.id);
        } else if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
          if (window.innerWidth > 900 && !sticky.classList.contains('is-interactive')) return;
          e.preventDefault();
          const step = e.key === 'ArrowRight' ? 1 : -1;
          const nextMeta = SHEETS[(idx + step + SHEETS.length) % SHEETS.length];
          if (nextMeta) {
            setActiveSheet(nextMeta.id, true, true);
            if (artEls[nextMeta.id]) artEls[nextMeta.id].focus();
            if (window.innerWidth <= 900) scrollMobileCardToCenter(nextMeta.id);
          }
        }
      });
    });

    SHEETS.forEach((meta, idx) => {
      const btn = dotEls[meta.id];
      if (!btn) return;
      btn.addEventListener('click', () => {
        const isMobileNow = window.innerWidth <= 900;
        setActiveSheet(meta.id, true, isMobileNow);
        if (isMobileNow) scrollMobileCardToCenter(meta.id);
      });
      btn.addEventListener('keydown', e => {
        if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
          e.preventDefault();
          const step = e.key === 'ArrowRight' ? 1 : -1;
          const nextMeta = SHEETS[(idx + step + SHEETS.length) % SHEETS.length];
          if (nextMeta) {
            setActiveSheet(nextMeta.id, true, true);
            if (dotEls[nextMeta.id]) dotEls[nextMeta.id].focus();
            if (window.innerWidth <= 900) scrollMobileCardToCenter(nextMeta.id);
          }
        }
      });
    });

    canvas.addEventListener('click', e => {
      if (window.innerWidth <= 900) return;
      if (!sticky.classList.contains('is-interactive') || !activeSheetId) return;
      if (e.target === canvas || e.target === sheetsLayer) {
        setActiveSheet(null, true, true);
      }
    });

    sheetsLayer.addEventListener('scroll', () => {
      if (window.innerWidth > 900) return;
      if (mobileScrollRafId !== null) return;
      mobileScrollRafId = requestAnimationFrame(() => {
        mobileScrollRafId = null;
        const centerX = sheetsLayer.scrollLeft + sheetsLayer.clientWidth * 0.5;
        let closestId = null;
        let bestDist = Infinity;
        SHEETS.forEach(meta => {
          const card = sheetEls[meta.id];
          if (!card) return;
          const cardCenter = card.offsetLeft + card.offsetWidth * 0.5;
          const dist = Math.abs(cardCenter - centerX);
          if (dist < bestDist) {
            bestDist = dist;
            closestId = meta.id;
          }
        });
        if (closestId && closestId !== activeSheetId) {
          setActiveSheet(closestId, false, true);
        }
      });
    }, { passive: true });

    function tickPointer() {
      curPx += (targetPx - curPx) * 0.12;
      curPy += (targetPy - curPy) * 0.12;
      canvas.style.setProperty('--ny-px', curPx.toFixed(4));
      canvas.style.setProperty('--ny-py', curPy.toFixed(4));

      if (Math.abs(targetPx - curPx) > 0.002 || Math.abs(targetPy - curPy) > 0.002) {
        pointerRafId = requestAnimationFrame(tickPointer);
      } else {
        pointerRafId = null;
      }
    }

    sticky.addEventListener('pointermove', e => {
      if (window.innerWidth <= 900) return;
      const rect = sticky.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      targetPx = clamp(((e.clientX - rect.left) / rect.width) * 2 - 1, -1, 1);
      targetPy = clamp(((e.clientY - rect.top) / rect.height) * 2 - 1, -1, 1);
      if (pointerRafId === null) {
        pointerRafId = requestAnimationFrame(tickPointer);
      }
    }, { passive: true });

    sticky.addEventListener('pointerleave', () => {
      targetPx = 0;
      targetPy = 0;
      if (pointerRafId === null) {
        pointerRafId = requestAnimationFrame(tickPointer);
      }
    }, { passive: true });

    function getAnchorPoint(box, pin) {
      switch (pin) {
        case 'tl': return { x: box.x, y: box.y };
        case 'tr': return { x: box.x + box.w, y: box.y };
        case 'bl': return { x: box.x, y: box.y + box.h };
        case 'br': return { x: box.x + box.w, y: box.y + box.h };
        case 'tc': return { x: box.x + box.w * 0.5, y: box.y };
        case 'bc': return { x: box.x + box.w * 0.5, y: box.y + box.h };
        default:   return { x: box.x + box.w * 0.5, y: box.y + box.h * 0.5 };
      }
    }

    function updateLayout(nowTs) {
      scrollRafId = null;
      if (homeView.style.display === 'none') return;

      const isMobile = window.innerWidth <= 900;
      const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      if (isMobile) {
        smoothP = null;
        lastScrollTs = 0;
        if (appliedScaleW !== 0) {
          Object.values(sheetEls).forEach(node => {
            node.style.width = '';
            node.style.removeProperty('--sheet-tx');
            node.style.removeProperty('--sheet-ty');
            node.style.removeProperty('--sheet-rot');
            node.style.removeProperty('--sheet-scale');
            node.style.zIndex = '';
          });
          appliedScaleW = 0;
        }
        if (heroSpecRail) heroSpecRail.style.opacity = '';
        scrollCue.style.opacity = '';
        heroOverlay.style.opacity = '1';
        heroOverlay.style.transform = 'none';
        heroOverlay.classList.remove('is-hidden-phase');
        sticky.classList.add('is-interactive');
        Object.values(jumpEls).forEach(j => { j.tabIndex = 0; });
        if (!activeSheetId && !userPicked) setActiveSheet('study', false, true);
        return;
      }

      const cRect = canvas.getBoundingClientRect();
      const cw = cRect.width || 1280;
      const ch = cRect.height || 780;

      let targetP = 1;
      if (!reduced) {
        const tRect = track.getBoundingClientRect();
        const sRect = sticky.getBoundingClientRect();
        const maxScroll = Math.max(1, tRect.height - sRect.height);
        targetP = clamp(-tRect.top / maxScroll, 0, 1);
      }

      const ts = typeof nowTs === 'number' ? nowTs : (typeof performance !== 'undefined' ? performance.now() : Date.now());
      if (reduced || smoothP === null) {
        smoothP = targetP;
        lastScrollTs = 0;
      } else {
        const dt = lastScrollTs ? clamp((ts - lastScrollTs) / 1000, 0.004, 0.064) : 0.016;
        lastScrollTs = ts;
        const alpha = 1 - Math.exp(-dt * 13);
        smoothP += (targetP - smoothP) * alpha;
        if (Math.abs(targetP - smoothP) < 0.0005) {
          smoothP = targetP;
          lastScrollTs = 0;
        }
      }
      const p = smoothP;

      const scaleW = clamp(cw / 1440, 0.72, 1.06);
      const scaleChanged = Math.abs(scaleW - appliedScaleW) > 0.0005;
      if (scaleChanged) {
        appliedScaleW = scaleW;
        SHEETS.forEach(meta => {
          const node = sheetEls[meta.id];
          if (node) node.style.width = `${(meta.expanded.w * scaleW).toFixed(1)}px`;
        });
      }

      frame.style.opacity = clamp(1 - p / 0.34, 0, 1).toFixed(3);
      grid.style.opacity = (clamp((p - 0.14) / 0.58, 0, 1) * 0.52).toFixed(3);

      const railOp = reduced ? 0 : clamp(1 - p / 0.16, 0, 1);
      if (heroSpecRail) heroSpecRail.style.opacity = railOp.toFixed(3);
      scrollCue.style.opacity = railOp.toFixed(3);

      const heroOp = reduced ? 0 : clamp(1 - p / 0.23, 0, 1);
      const heroY = reduced ? 0 : lerp(0, -22, clamp(p / 0.24, 0, 1));
      heroOverlay.style.opacity = heroOp.toFixed(3);
      heroOverlay.style.transform = `translate3d(0, ${heroY.toFixed(1)}px, 0)`;
      heroOverlay.classList.toggle('is-hidden-phase', heroOp <= 0.04);

      const lockOp = reduced ? 1 : clamp((p - 0.27) / 0.26, 0, 1);
      const lockY = reduced ? 0 : lerp(14, 0, lockOp);
      lockup.style.opacity = lockOp.toFixed(3);
      lockup.style.transform = `translate3d(0, ${lockY.toFixed(1)}px, 0)`;
      sticky.classList.toggle('is-expanded-phase', p >= 0.27 || reduced);

      const interactive = p >= 0.45 || reduced;
      sticky.classList.toggle('is-interactive', interactive);
      dotsBar.classList.toggle('is-visible', interactive);
      if (interactive) syncDotGlider();

      if (cueText) {
        cueText.textContent = interactive ? t.cueInteractive : t.cueIdle;
      }

      if ((p >= 0.78 || reduced) && !userPicked && !activeSheetId) {
        setActiveSheet('centerpiece', false, true);
      } else if (p < 0.35 && !userPicked && activeSheetId) {
        setActiveSheet(null, false, true);
      }

      const boxes = {};

      SHEETS.forEach(meta => {
        const node = sheetEls[meta.id];
        const compactBox = meta.compact;
        const localP = clamp((p - meta.stagger) / (1 - meta.stagger), 0, 1);
        const ep = easeSmoothSpread(localP);

        const lPct = lerp(compactBox.l, meta.expanded.l, ep);
        const tPct = lerp(compactBox.t, meta.expanded.t, ep);
        const baseW = meta.expanded.w * appliedScaleW;
        const baseH = Math.max(2, (baseW - 2) * (meta.imgH / meta.imgW) + 2);
        const wPx = lerp(compactBox.w, meta.expanded.w, ep) * appliedScaleW;
        const hPx = Math.max(2, (wPx - 2) * (meta.imgH / meta.imgW) + 2);
        const rot = lerp(compactBox.r, meta.expanded.r, ep);
        const sc = lerp(compactBox.s, meta.expanded.s, ep);
        const ratio = (wPx / baseW) * sc;

        const x = (lPct / 100) * cw;
        const y = (tPct / 100) * ch;
        const tx = x + (wPx - baseW) * 0.5;
        const ty = y + (hPx - baseH) * 0.5;

        node.style.setProperty('--sheet-tx', `${tx.toFixed(1)}px`);
        node.style.setProperty('--sheet-ty', `${ty.toFixed(1)}px`);
        node.style.setProperty('--sheet-rot', `${rot.toFixed(2)}deg`);
        node.style.setProperty('--sheet-scale', ratio.toFixed(4));
        node.style.zIndex = String(ep > 0.5 ? meta.expanded.z : compactBox.z);

        boxes[meta.id] = { x, y, w: wPx, h: hPx };
      });

      const drawRaw = clamp((p - 0.18) / 0.64, 0, 1);
      const drawT = easeInOutCubic(drawRaw);
      const edgeOp = clamp((p - 0.15) / 0.22, 0, 1);
      edgeRecords.forEach(rec => {
        const b1 = boxes[rec.from];
        const b2 = boxes[rec.to];
        if (!b1 || !b2) return;
        const pt1 = getAnchorPoint(b1, rec.fromPin);
        const pt2 = getAnchorPoint(b2, rec.toPin);
        const ex = lerp(pt1.x, pt2.x, drawT);
        const ey = lerp(pt1.y, pt2.y, drawT);
        const dx = ex - pt1.x;
        const dy = ey - pt1.y;
        const c1x = pt1.x + dx * 0.45;
        const c1y = pt1.y + dy * 0.08;
        const c2x = pt1.x + dx * 0.55;
        const c2y = ey - dy * 0.08;
        rec.el.setAttribute(
          'd',
          `M ${pt1.x.toFixed(1)} ${pt1.y.toFixed(1)} C ${c1x.toFixed(1)} ${c1y.toFixed(1)}, ${c2x.toFixed(1)} ${c2y.toFixed(1)}, ${ex.toFixed(1)} ${ey.toFixed(1)}`
        );
        rec.el.style.opacity = edgeOp.toFixed(3);
      });

      const dotOp = clamp((p - 0.34) / 0.44, 0, 1);
      anchorSquares.forEach(({ meta, el }) => {
        const b = boxes[meta.id];
        if (!b) return;
        const pt = getAnchorPoint(b, meta.anchorSide);
        el.setAttribute('x', (pt.x - 3.5).toFixed(1));
        el.setAttribute('y', (pt.y - 3.5).toFixed(1));
        el.style.opacity = dotOp.toFixed(3);
      });

      if (!reduced && Math.abs(targetP - smoothP) >= 0.0005 && scrollRafId === null) {
        scrollRafId = requestAnimationFrame(updateLayout);
      }
    }

    function requestUpdate() {
      if (scrollRafId === null) {
        scrollRafId = requestAnimationFrame(updateLayout);
      }
    }

    window.addEventListener('scroll', requestUpdate, { passive: true });
    window.addEventListener('resize', () => {
      smoothP = null;
      lastScrollTs = 0;
      syncDotGlider();
      requestUpdate();
    }, { passive: true });
    window.addEventListener('hashchange', () => setTimeout(() => {
      smoothP = null;
      lastScrollTs = 0;
      requestUpdate();
    }, 80));

    if (typeof ResizeObserver !== 'undefined') {
      const ro = new ResizeObserver(requestUpdate);
      ro.observe(canvas);
    }

    updateLayout();
    setTimeout(requestUpdate, 180);
  }

  function revealAllInside(root) {
    if (!root) return;
    if (root.hasAttribute && root.hasAttribute('data-reveal')) {
      root.classList.add('is-revealed');
    }
    root.querySelectorAll('[data-reveal], .reveal-cascade-item').forEach(el => {
      el.classList.add('is-revealed');
    });
  }

  function triggerLayoutSync() {
    requestAnimationFrame(() => {
      window.dispatchEvent(new Event('resize'));
    });
  }

  function enhanceSmoothDetails(detailsEl) {
    if (!detailsEl || detailsEl.dataset.smoothBound) return;
    const summary = detailsEl.querySelector(':scope > summary');
    if (!summary) return;
    detailsEl.dataset.smoothBound = '1';

    summary.addEventListener('click', e => {
      const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      if (reduced || typeof detailsEl.animate !== 'function') return;
      e.preventDefault();

      if (detailsEl._detAnim) {
        try { detailsEl._detAnim.cancel(); } catch {}
        detailsEl._detAnim = null;
      }

      if (!detailsEl.open) {
        const startH = detailsEl.offsetHeight;
        detailsEl.classList.remove('is-closing');
        detailsEl.open = true;
        revealAllInside(detailsEl);
        const endH = detailsEl.offsetHeight;
        if (endH <= startH + 2) {
          triggerLayoutSync();
          return;
        }
        detailsEl.style.overflow = 'hidden';
        const anim = detailsEl.animate(
          [{ height: `${startH}px` }, { height: `${endH}px` }],
          { duration: 250, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' }
        );
        detailsEl._detAnim = anim;
        const finishOpen = () => {
          detailsEl.style.overflow = '';
          if (detailsEl._detAnim === anim) detailsEl._detAnim = null;
          triggerLayoutSync();
        };
        anim.onfinish = finishOpen;
        anim.oncancel = finishOpen;
      } else {
        const startH = detailsEl.offsetHeight;
        const cs = getComputedStyle(detailsEl);
        const endH = Math.ceil(
          summary.offsetHeight +
          (parseFloat(cs.borderTopWidth) || 0) +
          (parseFloat(cs.borderBottomWidth) || 0) +
          (parseFloat(cs.paddingTop) || 0) +
          (parseFloat(cs.paddingBottom) || 0)
        );
        if (startH <= endH + 2) {
          detailsEl.open = false;
          detailsEl.classList.remove('is-closing');
          triggerLayoutSync();
          return;
        }
        detailsEl.classList.add('is-closing');
        detailsEl.style.overflow = 'hidden';
        const anim = detailsEl.animate(
          [{ height: `${startH}px` }, { height: `${endH}px` }],
          { duration: 210, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' }
        );
        detailsEl._detAnim = anim;
        anim.onfinish = () => {
          detailsEl.open = false;
          detailsEl.classList.remove('is-closing');
          detailsEl.style.overflow = '';
          if (detailsEl._detAnim === anim) detailsEl._detAnim = null;
          triggerLayoutSync();
        };
        anim.oncancel = () => {
          detailsEl.classList.remove('is-closing');
          detailsEl.style.overflow = '';
          if (detailsEl._detAnim === anim) detailsEl._detAnim = null;
        };
      }
    });
  }

  function createDisclosure(id, summaryText) {
    const details = document.createElement('details');
    details.className = 'ny-compact-disclosure';
    details.id = id;

    const summary = document.createElement('summary');
    summary.className = 'ny-disclosure-summary';
    const label = document.createElement('span');
    label.textContent = summaryText;
    const chev = document.createElement('span');
    chev.className = 'ny-disclosure-chevron';
    chev.setAttribute('aria-hidden', 'true');
    chev.textContent = '▾';
    summary.appendChild(label);
    summary.appendChild(chev);

    const body = document.createElement('div');
    body.className = 'ny-disclosure-body';

    details.appendChild(summary);
    details.appendChild(body);

    details.addEventListener('toggle', () => {
      if (details.open) {
        revealAllInside(details);
        triggerLayoutSync();
      }
    });

    enhanceSmoothDetails(details);
    return { details, body };
  }

  function buildHub(hubSection, cfg) {
    if (!hubSection || hubSection.querySelector('.ny-hub-shell')) return null;

    hubSection.classList.add('ny-has-hub');

    const head = hubSection.querySelector('.section-head');
    if (head && cfg.headEyebrow && cfg.headDesc) {
      const eyebrow = head.querySelector('.section-eyebrow');
      const desc = head.querySelector('.section-desc');
      if (eyebrow) eyebrow.textContent = cfg.headEyebrow;
      if (desc) desc.textContent = cfg.headDesc;
    }

    const shell = document.createElement('div');
    shell.className = 'ny-hub-shell';

    const bar = document.createElement('div');
    bar.className = 'ny-hub-bar';

    const tabList = document.createElement('div');
    tabList.className = 'ny-hub-tabs';
    tabList.setAttribute('role', 'tablist');
    tabList.setAttribute('aria-label', cfg.tablistAria);

    const glider = document.createElement('span');
    glider.className = 'ny-hub-glider';
    glider.setAttribute('aria-hidden', 'true');
    tabList.appendChild(glider);

    const panelsWrap = document.createElement('div');
    panelsWrap.className = 'ny-hub-panels';

    const tabBtns = [];
    const panels = [];
    const tabIndexById = {};

    cfg.tabs.forEach((spec, idx) => {
      tabIndexById[spec.id] = idx;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'ny-hub-tab' + (idx === 0 ? ' is-active' : '');
      btn.id = `ny-hub-tab-${spec.id}`;
      btn.setAttribute('role', 'tab');
      btn.setAttribute('aria-selected', idx === 0 ? 'true' : 'false');
      btn.setAttribute('aria-controls', `ny-hub-panel-${spec.id}`);
      btn.tabIndex = idx === 0 ? 0 : -1;
      btn.textContent = spec.label;
      tabList.appendChild(btn);
      tabBtns.push(btn);

      const panel = document.createElement('div');
      panel.className = 'ny-hub-panel';
      panel.id = `ny-hub-panel-${spec.id}`;
      panel.setAttribute('role', 'tabpanel');
      panel.setAttribute('aria-labelledby', btn.id);
      if (idx !== 0) panel.hidden = true;
      spec.populate(panel);
      panelsWrap.appendChild(panel);
      panels.push(panel);
    });

    bar.appendChild(tabList);
    if (cfg.statusLink) {
      const statusLink = document.createElement('a');
      statusLink.href = cfg.statusLink.href;
      statusLink.className = cfg.statusLink.className;
      if (cfg.statusLink.style) statusLink.setAttribute('style', cfg.statusLink.style);
      statusLink.innerHTML = cfg.statusLink.html;
      bar.appendChild(statusLink);
    }

    shell.appendChild(bar);
    shell.appendChild(panelsWrap);
    hubSection.appendChild(shell);

    let currentIdx = 0;

    const syncHubGlider = () => {
      if (
        window.innerWidth <= 600 ||
        tabBtns.length < 2 ||
        Math.abs(tabBtns[tabBtns.length - 1].offsetTop - tabBtns[0].offsetTop) > 6
      ) {
        tabList.classList.remove('has-glider');
        return;
      }
      const activeBtn = tabBtns[currentIdx];
      if (!activeBtn || activeBtn.offsetWidth === 0) {
        tabList.classList.remove('has-glider');
        return;
      }
      tabList.classList.add('has-glider');
      glider.style.width = `${activeBtn.offsetWidth}px`;
      glider.style.transform = `translate3d(${activeBtn.offsetLeft}px, 0, 0)`;
    };

    const activateTab = (idx, moveFocus, animatePanel) => {
      const changed = idx !== currentIdx;
      const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      const startH = (animatePanel && changed && !reduced) ? panelsWrap.offsetHeight : 0;
      if (typeof panelsWrap._morphCleanup === 'function') panelsWrap._morphCleanup();
      currentIdx = idx;
      tabBtns.forEach((btn, i) => {
        const on = i === idx;
        btn.classList.toggle('is-active', on);
        btn.setAttribute('aria-selected', String(on));
        btn.tabIndex = on ? 0 : -1;
        if (on && moveFocus) btn.focus();
      });
      panels.forEach((panel, i) => {
        const on = i === idx;
        panel.classList.remove('is-entering');
        panel.hidden = !on;
        if (on) {
          revealAllInside(panel);
          if (animatePanel && changed) {
            panel.classList.add('is-entering');
            panel.addEventListener('animationend', () => panel.classList.remove('is-entering'), { once: true });
          }
        }
      });
      if (animatePanel && changed && !reduced && startH > 0) {
        panelsWrap.style.transition = 'none';
        panelsWrap.style.height = '';
        const endH = panelsWrap.offsetHeight;
        if (endH > 0 && Math.abs(endH - startH) >= 2) {
          panelsWrap.style.overflow = 'hidden';
          panelsWrap.style.height = `${startH}px`;
          void panelsWrap.offsetHeight;
          panelsWrap.style.transition = '';
          panelsWrap.style.height = `${endH}px`;
          const done = ev => {
            if (ev && (ev.target !== panelsWrap || ev.propertyName !== 'height')) return;
            panelsWrap.style.height = '';
            panelsWrap.style.overflow = '';
            panelsWrap.removeEventListener('transitionend', done);
            panelsWrap._morphCleanup = null;
          };
          panelsWrap._morphCleanup = () => {
            panelsWrap.removeEventListener('transitionend', done);
            panelsWrap.style.transition = '';
            panelsWrap.style.height = '';
            panelsWrap.style.overflow = '';
            panelsWrap._morphCleanup = null;
          };
          panelsWrap.addEventListener('transitionend', done);
        } else {
          panelsWrap.style.transition = '';
        }
      }
      syncHubGlider();
      triggerLayoutSync();
    };

    tabBtns.forEach((btn, idx) => {
      btn.addEventListener('click', () => activateTab(idx, false, true));
      btn.addEventListener('keydown', e => {
        if (e.key === 'ArrowRight') {
          e.preventDefault();
          activateTab((idx + 1) % tabBtns.length, true, true);
        } else if (e.key === 'ArrowLeft') {
          e.preventDefault();
          activateTab((idx - 1 + tabBtns.length) % tabBtns.length, true, true);
        }
      });
    });

    window.addEventListener('resize', () => requestAnimationFrame(syncHubGlider), { passive: true });
    window.addEventListener('hashchange', () => setTimeout(syncHubGlider, 60));
    requestAnimationFrame(syncHubGlider);
    setTimeout(syncHubGlider, 180);

    revealAllInside(hubSection);

    return {
      hubSection,
      activateById(tabId) {
        if (Object.prototype.hasOwnProperty.call(tabIndexById, tabId)) {
          activateTab(tabIndexById[tabId], false, true);
        }
      }
    };
  }

  function appendSubFoot(panel, href, text, className, styleText) {
    const subFoot = document.createElement('div');
    subFoot.className = 'ny-hub-subfoot';
    const link = document.createElement('a');
    link.href = href;
    link.className = className || 'btn-outline';
    if (styleText) link.setAttribute('style', styleText);
    link.textContent = text;
    subFoot.appendChild(link);
    panel.appendChild(subFoot);
  }

  function streamlineZh() {
    const archEl = document.getElementById('home-arch');
    const contrastEl = document.getElementById('home-contrast');
    const capEl = document.getElementById('home-capabilities');
    const galEl = document.getElementById('home-gallery');
    const trustEl = document.getElementById('home-trust');

    const hub = buildHub(archEl, {
      headEyebrow: '核心机制 · 一屏看透',
      headDesc: '空间有距离、记忆归本机、对话接得住生活；点击下方页签按需切换细节。',
      tablistAria: '核心机制与能力展示切换',
      statusLink: {
        href: '#status-matrix',
        className: 'btn-outline',
        html: '已完成 / 未完成对照 <span class="arrow-nudge">→</span>'
      },
      tabs: [
        {
          id: 'bento',
          label: '四大机制',
          populate(panel) {
            const bentoGrid = archEl ? archEl.querySelector('.bento-grid') : null;
            const ecoStrip = archEl ? archEl.querySelector('.eco-strip') : null;
            if (bentoGrid) panel.appendChild(bentoGrid);
            if (ecoStrip) ecoStrip.remove();
          }
        },
        {
          id: 'contrast',
          label: '对话对比',
          populate(panel) {
            const shell = contrastEl ? contrastEl.querySelector('.contrast-shell') : null;
            if (shell) panel.appendChild(shell);
            appendSubFoot(panel, '#configuration', '人设与模型写法 →', 'btn-outline');
          }
        },
        {
          id: 'gallery',
          label: '小镇与人设',
          populate(panel) {
            if (!galEl) return;
            Array.from(galEl.querySelectorAll('.gallery-block')).forEach(block => {
              panel.appendChild(block);
            });
          }
        },
        {
          id: 'caps',
          label: '已实装清单 (8)',
          populate(panel) {
            const capGrid = capEl ? capEl.querySelector('.cap-grid') : null;
            if (capGrid) panel.appendChild(capGrid);
            appendSubFoot(panel, '#status-matrix', '查看完整「已完成 / 未完成」对照表 →', 'btn-outline');
          }
        }
      ]
    });

    if (hub) {
      const trustBar = trustEl ? trustEl.querySelector('.trust-verify-bar') : null;
      if (trustBar) {
        const factsWrap = trustBar.querySelector('.trust-verify-facts');
        if (factsWrap) {
          const byokPill = document.createElement('span');
          byokPill.className = 'trust-fact-pill is-static';
          const pillTxt = document.createElement('span');
          pillTxt.textContent = '自带密钥 · DeepSeek / OpenAI / Claude / Ollama';
          byokPill.appendChild(pillTxt);
          factsWrap.insertBefore(byokPill, factsWrap.firstChild);
        }
        const trustCard = document.createElement('div');
        trustCard.className = 'ny-hub-trust-bar';
        trustCard.appendChild(trustBar);
        archEl.appendChild(trustCard);
      }

      [contrastEl, capEl, galEl, trustEl].forEach(node => {
        if (node) node.remove();
      });
    }

    // Slim #home-evolution: keep Sunday countdown + top 2 releases visible
    const evoSection = document.getElementById('home-evolution');
    if (evoSection) {
      const evoStage = document.getElementById('evo-stage');
      const feed = document.getElementById('home-release-feed');
      const archivedRows = feed ? Array.from(feed.querySelectorAll('.release-row')).slice(2) : [];

      if ((evoStage || archivedRows.length > 0) && !document.getElementById('ny-evo-disclosure')) {
        const countLabel = archivedRows.length > 0 ? `与更早 ${archivedRows.length} 个版本记录` : '';
        const { details, body } = createDisclosure(
          'ny-evo-disclosure',
          `展开完整版本演进时间轴（v0.1 → v1.0 规划）${countLabel}`
        );

        if (evoStage) body.appendChild(evoStage);
        if (archivedRows.length > 0) {
          const archivedFeed = document.createElement('div');
          archivedFeed.className = 'release-feed is-archived';
          archivedRows.forEach(row => archivedFeed.appendChild(row));
          body.appendChild(archivedFeed);
        }

        const anchor = feed || document.getElementById('weekly-release-bar');
        if (anchor) {
          anchor.insertAdjacentElement('afterend', details);
        } else {
          evoSection.appendChild(details);
        }
      }
    }

    // Slim #home-faq
    const faqSection = document.getElementById('home-faq');
    if (faqSection) {
      const onboard = faqSection.querySelector('.onboard-steps');
      if (onboard) onboard.remove();
      const faqTitle = document.getElementById('faq-heading');
      if (faqTitle) faqTitle.textContent = '常见疑问解答';
    }

    // Fold SmartScreen + API Key setup grid in #home-downloads
    const guideGrid = document.getElementById('beginner-guide-grid');
    if (guideGrid && !document.getElementById('ny-guide-disclosure')) {
      const { details, body } = createDisclosure(
        'ny-guide-disclosure',
        '首次安装防卡壳：Windows 蓝框放行图解 & 3 分钟填密钥 / 连 Ollama 傻瓜指南'
      );
      guideGrid.parentNode.insertBefore(details, guideGrid);
      body.appendChild(guideGrid);
    }

    return {
      hub,
      anchorMap: {
        'home-contrast': 'contrast',
        'home-gallery': 'gallery',
        'home-capabilities': 'caps',
        'home-arch': 'bento',
        'home-trust': 'bento'
      }
    };
  }

  function streamlineEn() {
    const capEl = document.getElementById('en-capabilities');
    const contrastEl = document.getElementById('en-contrast');
    const galEl = document.getElementById('en-gallery');

    const headLink = capEl ? capEl.querySelector('.section-head > a.btn-outline') : null;
    if (headLink) headLink.remove();

    const hub = buildHub(capEl, {
      headEyebrow: 'Deterministic Backbone · One View',
      headDesc: 'Deterministic coordinates and local SQLite memory stay on disk while tabs below switch between capabilities, dialogue contrast, worlds & personas, and BYOK support.',
      tablistAria: 'Switch mechanism and showcase views',
      statusLink: {
        href: 'docs/?doc=status-matrix',
        className: 'btn-outline',
        html: 'Status Matrix <span class="arrow-nudge">→</span>'
      },
      tabs: [
        {
          id: 'caps',
          label: 'Capabilities (8)',
          populate(panel) {
            const capGrid = capEl ? capEl.querySelector('.cap-grid') : null;
            if (capGrid) panel.appendChild(capGrid);
          }
        },
        {
          id: 'contrast',
          label: 'Dialogue Contrast',
          populate(panel) {
            const shell = contrastEl ? contrastEl.querySelector('.contrast-shell') : null;
            if (shell) panel.appendChild(shell);
            appendSubFoot(panel, 'docs/?doc=configuration', 'Persona & Model Guide →', 'btn-outline');
          }
        },
        {
          id: 'gallery',
          label: 'Worlds & Personas',
          populate(panel) {
            if (!galEl) return;
            Array.from(galEl.children).forEach(child => {
              if (!child.classList.contains('section-head')) {
                panel.appendChild(child);
              }
            });
          }
        },
        {
          id: 'eco',
          label: 'Local & BYOK',
          populate(panel) {
            const eco = document.getElementById('en-ecosystem');
            if (eco) panel.appendChild(eco);
          }
        }
      ]
    });

    if (hub) {
      [contrastEl, galEl].forEach(node => {
        if (node) node.remove();
      });
    }

    const dlSection = document.getElementById('en-downloads');
    const guideGrid = dlSection ? dlSection.querySelector('.setup-guides-grid') : null;
    if (guideGrid && !document.getElementById('ny-guide-disclosure')) {
      const { details, body } = createDisclosure(
        'ny-guide-disclosure',
        'First-Launch Guide: Windows SmartScreen 2-Step Walkthrough & 2-Min API Key / Ollama Setup'
      );
      guideGrid.parentNode.insertBefore(details, guideGrid);
      body.appendChild(guideGrid);
    }

    return {
      hub,
      anchorMap: {
        'en-contrast': 'contrast',
        'en-gallery': 'gallery',
        'en-capabilities': 'caps',
        'en-ecosystem': 'eco'
      }
    };
  }

  function streamlineJa() {
    const howEl = document.getElementById('ja-how');
    const contrastEl = document.getElementById('ja-contrast');
    const capEl = document.getElementById('ja-capabilities');
    const galEl = document.getElementById('ja-gallery');

    const hub = buildHub(howEl, {
      headEyebrow: 'アーキテクチャと暮らしの骨格',
      headDesc: '座標・徒歩距離・温度湿度・SQLite記憶をすべてローカルに保ち、下のタブで対話比較・街と人物・8つの実装済み機能を切り替えられます。',
      tablistAria: '仕組み・対話比較・街と機能タブ',
      statusLink: {
        href: 'docs/?doc=status-matrix',
        className: 'magpie-btn-ghost',
        style: 'height:36px;padding:0 14px;font-size:0.84rem;',
        html: '実装ステータス表 →'
      },
      tabs: [
        {
          id: 'how',
          label: '仕組み',
          populate(panel) {
            const flow = howEl ? howEl.querySelector('.hub-flow-shell') : null;
            if (flow) panel.appendChild(flow);
          }
        },
        {
          id: 'contrast',
          label: '対話比較',
          populate(panel) {
            const shell = contrastEl ? contrastEl.querySelector('.contrast-shell') : null;
            if (shell) panel.appendChild(shell);
            appendSubFoot(
              panel,
              'docs/?doc=configuration',
              'SOUL.md 設定ガイド →',
              'magpie-btn-ghost',
              'height:36px;padding:0 14px;font-size:0.84rem;'
            );
          }
        },
        {
          id: 'gallery',
          label: '街と人物',
          populate(panel) {
            if (!galEl) return;
            Array.from(galEl.children).forEach(child => {
              if (!child.classList.contains('section-head')) {
                panel.appendChild(child);
              }
            });
          }
        },
        {
          id: 'caps',
          label: '実装済み (8)',
          populate(panel) {
            if (!capEl) return;
            Array.from(capEl.children).forEach(child => {
              if (!child.classList.contains('section-head')) {
                panel.appendChild(child);
              }
            });
          }
        }
      ]
    });

    if (hub) {
      [contrastEl, capEl, galEl].forEach(node => {
        if (node) node.remove();
      });
    }

    const dlSection = document.getElementById('ja-downloads');
    const guideGrid = dlSection ? dlSection.querySelector('.setup-guides-grid') : null;
    if (guideGrid && !document.getElementById('ny-guide-disclosure')) {
      const { details, body } = createDisclosure(
        'ny-guide-disclosure',
        '初回起動ガイド：Windows SmartScreen 2ステップ図解 ＆ API キー / Ollama 接続手順'
      );
      guideGrid.parentNode.insertBefore(details, guideGrid);
      body.appendChild(guideGrid);
    }

    return {
      hub,
      anchorMap: {
        'ja-how': 'how',
        'ja-contrast': 'contrast',
        'ja-gallery': 'gallery',
        'ja-capabilities': 'caps'
      }
    };
  }

  function installSmartAnchorRedirect(streamResult) {
    const revealAnchorTarget = (id) => {
      if (!id) return;
      const targetEl = document.getElementById(id);
      if (!targetEl) return;
      if (targetEl.hasAttribute('data-reveal') || targetEl.classList.contains('reveal-cascade-item')) {
        targetEl.classList.add('is-revealed');
      }
      const ancestor = targetEl.closest ? targetEl.closest('[data-reveal]') : null;
      if (ancestor) ancestor.classList.add('is-revealed');
      targetEl.querySelectorAll('[data-reveal], .reveal-cascade-item').forEach(node => {
        node.classList.add('is-revealed');
      });
    };

    if (location.hash) revealAnchorTarget(location.hash.slice(1));
    window.addEventListener('hashchange', () => {
      if (location.hash) revealAnchorTarget(location.hash.slice(1));
    });

    const hasHub = Boolean(streamResult && streamResult.hub);
    const hub = hasHub ? streamResult.hub : null;
    const anchorMap = hasHub ? streamResult.anchorMap : null;

    document.addEventListener('click', e => {
      const link = e.target && e.target.closest ? e.target.closest('a[href^="#"], a[data-home-scroll]') : null;
      if (!link) return;
      const rawHash = (link.getAttribute('data-home-scroll') || link.getAttribute('href') || '').replace(/^#/, '');
      if (rawHash) revealAnchorTarget(rawHash);
      if (!hasHub || !rawHash || !Object.prototype.hasOwnProperty.call(anchorMap, rawHash)) return;

      e.preventDefault();
      e.stopPropagation();
      hub.activateById(anchorMap[rawHash]);

      const headerOffset = LANG === 'zh' ? 76 : 74;
      const top = Math.max(0, hub.hubSection.getBoundingClientRect().top + window.scrollY - headerOffset);
      window.scrollTo({ top, behavior: 'smooth' });
    }, true);
  }

  function streamlineLowerSections() {
    const homeView = getHomeRoot();
    if (!homeView || homeView.dataset.nyStreamlined === '1') return;
    homeView.dataset.nyStreamlined = '1';

    let result = null;
    if (LANG === 'zh') result = streamlineZh();
    else if (LANG === 'en') result = streamlineEn();
    else result = streamlineJa();

    installSmartAnchorRedirect(result);
    document.querySelectorAll('details.ny-compact-disclosure').forEach(enhanceSmoothDetails);
    triggerLayoutSync();
    setTimeout(triggerLayoutSync, 180);
  }

  function init() {
    mountHeroCollage();
    streamlineLowerSections();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
