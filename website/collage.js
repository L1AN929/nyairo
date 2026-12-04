/* ==========================================================================
   nyairo · Clean & Calm Streamlined Homepage (ZH / EN / JA)
   - Folds the optional 30s interactive sandbox calmly beneath the stage
   - Unifies middle mechanism/world showcase sections into a 4-tab hub
   - Preserves clean scroll-spy pacing and smooth <details> animations
   ========================================================================== */
(function () {
  'use strict';

  const BODY_CLS = document.body ? document.body.classList : null;
  const PATH_NAME = (window.location && window.location.pathname) || '/';
  const LANG_RAW = (document.documentElement.lang || 'zh-CN').toLowerCase();
  const LANG = (BODY_CLS && BODY_CLS.contains('ny-lang-ja')) || /^\/ja(\/|$)/i.test(PATH_NAME)
    ? 'ja'
    : ((BODY_CLS && BODY_CLS.contains('ny-lang-en')) || /^\/en(\/|$)/i.test(PATH_NAME)
      ? 'en'
      : (LANG_RAW.startsWith('ja') ? 'ja' : (LANG_RAW.startsWith('en') ? 'en' : 'zh')));

  function getHomeRoot() {
    return document.getElementById('view-home') || document.querySelector('main.home-view');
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

  function createDisclosure(id, summaryText, extraClass) {
    const details = document.createElement('details');
    details.className = extraClass ? `ny-compact-disclosure ${extraClass}` : 'ny-compact-disclosure';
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

  function foldTryoutIntoPreview(previewId, tryoutId, boxSelector, disclosureId, summaryText) {
    const previewEl = document.getElementById(previewId);
    const tryoutEl = document.getElementById(tryoutId);
    if (!previewEl || !tryoutEl) return null;

    const boxEl = tryoutEl.querySelector(boxSelector);
    if (!boxEl) return null;

    let wrapper = document.getElementById(disclosureId);
    if (!wrapper) {
      const { details, body } = createDisclosure(disclosureId, summaryText, 'ny-tryout-disclosure');
      body.appendChild(boxEl);
      const halo = previewEl.querySelector('.app-stage-halo');
      if (halo) {
        halo.insertAdjacentElement('afterend', details);
      } else {
        previewEl.appendChild(details);
      }
      wrapper = details;
    }

    tryoutEl.remove();
    return wrapper;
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
    foldTryoutIntoPreview(
      'home-preview',
      'home-tryout',
      '.ny-live-box',
      'ny-tryout-disclosure',
      '免下载先试一下：展开 30 秒网页互动小窗（试推窗淋雨、步行买关东煮与对话边界）'
    );

    const archEl = document.getElementById('home-arch');
    const contrastEl = document.getElementById('home-contrast');
    const capEl = document.getElementById('home-capabilities');
    const galEl = document.getElementById('home-gallery');
    const trustEl = document.getElementById('home-trust');
    const starterBar = contrastEl ? contrastEl.querySelector('.persona-starter-bar') : null;

    const hub = buildHub(archEl, {
      headEyebrow: '核心机制 · 一屏看透',
      headDesc: '空间有距离、记忆归本机、对话接得住生活；点击下方页签按需切换细节。',
      tablistAria: '核心机制与能力展示切换',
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
            if (starterBar) {
              panel.appendChild(starterBar);
            }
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
      [contrastEl, capEl, galEl, trustEl].forEach(node => {
        if (node) node.remove();
      });
    }

    const dlSection = document.getElementById('home-downloads');
    if (archEl && dlSection) {
      archEl.insertAdjacentElement('afterend', dlSection);
    }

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

    const faqSection = document.getElementById('home-faq');
    if (faqSection) {
      const onboard = faqSection.querySelector('.onboard-steps');
      if (onboard) onboard.remove();
      const faqTitle = document.getElementById('faq-heading');
      if (faqTitle) faqTitle.textContent = '常见疑问解答';
    }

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
    foldTryoutIntoPreview(
      'en-preview',
      'en-tryout',
      '.ny-live-box',
      'ny-tryout-disclosure',
      'Try before downloading: Open the 30-second interactive room & street sandbox'
    );

    const capEl = document.getElementById('en-capabilities');
    const contrastEl = document.getElementById('en-contrast');
    const galEl = document.getElementById('en-gallery');

    const headLink = capEl ? capEl.querySelector('.section-head > a.btn-outline') : null;
    if (headLink) headLink.remove();

    const hub = buildHub(capEl, {
      headEyebrow: 'Deterministic Backbone · One View',
      headDesc: 'Deterministic coordinates and local SQLite memory stay on disk while tabs below switch between capabilities, dialogue contrast, worlds & personas, and BYOK support.',
      tablistAria: 'Switch mechanism and showcase views',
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
    foldTryoutIntoPreview(
      'ja-preview',
      'ja-tryout',
      '.ny-live-box, .sandbox-shell',
      'ny-tryout-disclosure',
      '導入前にブラウザで体験：30秒インタラクティブ体験ウィンドウを開く'
    );

    const howEl = document.getElementById('ja-how');
    const contrastEl = document.getElementById('ja-contrast');
    const capEl = document.getElementById('ja-capabilities');
    const galEl = document.getElementById('ja-gallery');

    const hub = buildHub(howEl, {
      headEyebrow: 'アーキテクチャと暮らしの骨格',
      headDesc: '座標・徒歩距離・温度湿度・SQLite記憶をすべてローカルに保ち、下のタブで対話比較・街と人物・8つの実装済み機能を切り替えられます。',
      tablistAria: '仕組み・対話比較・街と機能タブ',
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

    const tryoutHashes = new Set(['home-tryout', 'en-tryout', 'ja-tryout']);

    const openTryoutDisclosure = () => {
      const details = document.getElementById('ny-tryout-disclosure');
      if (!details) return;
      details.open = true;
      revealAllInside(details);
      triggerLayoutSync();
      const headerOffset = LANG === 'zh' ? 76 : 74;
      const top = Math.max(0, details.getBoundingClientRect().top + window.scrollY - headerOffset);
      window.scrollTo({ top, behavior: 'smooth' });
    };

    if (location.hash) {
      const initId = location.hash.slice(1);
      if (tryoutHashes.has(initId)) openTryoutDisclosure();
      else revealAnchorTarget(initId);
    }

    window.addEventListener('hashchange', () => {
      if (!location.hash) return;
      const hId = location.hash.slice(1);
      if (tryoutHashes.has(hId)) openTryoutDisclosure();
      else revealAnchorTarget(hId);
    });

    const hasHub = Boolean(streamResult && streamResult.hub);
    const hub = hasHub ? streamResult.hub : null;
    const anchorMap = hasHub ? streamResult.anchorMap : null;

    document.addEventListener('click', e => {
      const link = e.target && e.target.closest ? e.target.closest('a[href^="#"], a[data-home-scroll]') : null;
      if (!link) return;
      const rawHash = (link.getAttribute('data-home-scroll') || link.getAttribute('href') || '').replace(/^#/, '');
      if (!rawHash) return;

      if (tryoutHashes.has(rawHash)) {
        e.preventDefault();
        e.stopPropagation();
        openTryoutDisclosure();
        return;
      }

      revealAnchorTarget(rawHash);
      if (!hasHub || !Object.prototype.hasOwnProperty.call(anchorMap, rawHash)) return;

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
    initMobileStripMasks();
    document.querySelectorAll('details.ny-compact-disclosure').forEach(enhanceSmoothDetails);
    triggerLayoutSync();
    setTimeout(triggerLayoutSync, 180);
  }

  function initMobileStripMasks() {
    ['stage-seg', 'stage-world-bar'].forEach(id => {
      const strip = document.getElementById(id);
      if (!strip || strip.dataset.nyMaskBound === '1') return;
      strip.dataset.nyMaskBound = '1';

      const syncMask = () => {
        const hasOverflow = strip.scrollWidth > strip.clientWidth + 4;
        const atStart = strip.scrollLeft <= 4;
        const atEnd = strip.scrollLeft + strip.clientWidth >= strip.scrollWidth - 4;
        strip.style.setProperty('--fade-l', hasOverflow && !atStart ? '18px' : '0px');
        strip.style.setProperty('--fade-r', hasOverflow && !atEnd ? '22px' : '0px');
      };

      strip.addEventListener('scroll', syncMask, { passive: true });
      strip.addEventListener('click', e => {
        if (window.innerWidth > 900) return;
        const btn = e.target && e.target.closest ? e.target.closest('button') : null;
        if (!btn) return;
        requestAnimationFrame(() => {
          const targetLeft = Math.max(0, btn.offsetLeft - (strip.clientWidth - btn.offsetWidth) * 0.5);
          strip.scrollTo({ left: targetLeft, behavior: 'smooth' });
          setTimeout(syncMask, 280);
          setTimeout(syncMask, 480);
        });
      });
      window.addEventListener('resize', syncMask, { passive: true });
      requestAnimationFrame(syncMask);
      setTimeout(syncMask, 220);
    });
  }

  function init() {
    if (document.body) {
      document.body.classList.add('ny-clean-home');
      document.body.classList.remove('ny-variant-topright', 'ny-style-ink');
    }
    const oldTrack = document.getElementById('ny-collage-track');
    if (oldTrack) oldTrack.remove();
    streamlineLowerSections();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
