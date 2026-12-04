/* ==========================================================================
   nyairo Localized Documentation Center Engine (/en/docs/ & /ja/docs/)
   Mirrors app.js v080-55 docs reader, search, Style A palette & Option 6 theme
   ========================================================================== */

const DOCS_LOCALE = window.NYAIRO_DOCS_LOCALE === 'ja' ? 'ja' : 'en';

const I18N = {
  en: {
    siteTitle: 'nyairo Docs',
    docTitleSuffix: 'nyairo Docs',
    homeUrl: '../',
    zhBase: '../../',
    otherDocsBase: '../../ja/docs/',
    canonicalBase: 'https://nyairo.com/en/docs/',
    homeLabel: 'Home',
    docsLabel: 'Docs',
    defaultCategory: 'Docs',
    openNavLabel: 'Open navigation and docs outline',
    closeNavLabel: 'Close navigation and docs outline',
    minRead: (mins, secs) => secs > 0 ? `~${mins} min read · ${secs} sections` : `~${mins} min read`,
    mobileTocSummary: n => `On this page (${n})`,
    prevLabel: 'Previous',
    nextLabel: 'Next',
    backHomeLabel: 'Back to Site',
    backHomeTitle: '← nyairo Home',
    restartLabel: 'Start Over',
    firstDocTitle: 'Overview & Core Capabilities →',
    communityPrompt: 'Hit a setup snag or spot a doc issue?',
    qqLabel: 'QQ Group · 1126943805',
    qqTitle: 'Click to copy official QQ group number',
    copy: 'Copy',
    copiedBtn: 'Copied ✓',
    copiedShort: 'Copied ✓',
    copyManual: 'Press Ctrl+C',
    copySectionAria: 'Copy direct link to this section',
    copySectionTitle: 'Click to copy link to this section',
    anchorCopied: '✓ Copied',
    toggleToLight: 'Switch to Light mode',
    toggleToDark: 'Switch to Dark mode',
    searchEmpty: q => `No results found for “<strong>${escapeHtml(q)}</strong>”`,
    searchEmptySub: 'Try a shorter keyword or pick one of the popular topics below.',
    searchEmptyReset: 'Clear search',
    searchClearAria: 'Clear input',
    searchClearTitle: 'Clear',
    searchQuickLabel: 'Popular:',
    searchQuickAria: 'Popular topics',
    searchCountDefault: n => `${n} shortcuts`,
    searchCountMatches: n => `${n} results`,
    searchPreviewFallback: 'Documentation preview',
    searchOutlineLabel: 'Sections in this chapter',
    searchOpenDocCta: 'Open this chapter →',
    searchOpenSectionCta: 'Jump to section →',
    searchRunActionCta: 'Run action →',
    searchChaptersStatus: n => `${n} Chapters Indexed`,
    searchHotTopics: [
      { label: 'Windows Setup', q: 'Windows' },
      { label: 'DeepSeek Key', q: 'DeepSeek' },
      { label: 'Local Ollama', q: 'Ollama' },
      { label: 'Procedural Towns', q: 'procedural' },
      { label: 'WeChat', q: 'WeChat' },
      { label: 'SOUL.md', q: 'SOUL.md' },
      { label: 'Uninstall', q: 'uninstall' }
    ],
    badgeHeading: 'Section',
    badgeDoc: 'Chapter',
    badgeGo: 'Go',
    cliCopiedToast: 'Copied Linux / WSL install command',
    cliCopyFailToast: 'Clipboard restricted — please copy from the guide manually',
    palettes: {
      'deep-sea-sakura': { light: '#f5efea', dark: '#0c0b0d', dayInk: '#122e8a', nightInk: '#f4c2d1', short: 'Sea', title: 'Deep Sea · Sakura', index: '01 / 06' },
      'forest-mint': { light: '#f4f1ea', dark: '#0a0e0d', dayInk: '#164638', nightInk: '#a9dec6', short: 'Mint', title: 'Forest · Mint', index: '02 / 06' },
      'burgundy-rosewood': { light: '#f7f1ee', dark: '#0d0a0c', dayInk: '#73142c', nightInk: '#e6b3bd', short: 'Rose', title: 'Burgundy · Rose', index: '03 / 06' },
      'iris-lilac': { light: '#f5f2f8', dark: '#0b0a10', dayInk: '#3e277a', nightInk: '#d5c3f8', short: 'Iris', title: 'Iris · Lilac', index: '04 / 06' },
      'glacier-porcelain': { light: '#f2f5f9', dark: '#0a0c10', dayInk: '#164b8a', nightInk: '#b6d8f8', short: 'Ice', title: 'Glacier · Ice', index: '05 / 06' },
      'berry-peach': { light: '#faf4f5', dark: '#0e0b0c', dayInk: '#8f2d4b', nightInk: '#f8cad6', short: 'Peach', title: 'Berry · Peach', index: '06 / 06' }
    },
    mobileHomeChips: [
      { href: '../', label: '← Home', primary: true },
      { href: '../#en-preview', label: 'Preview' },
      { href: '../#en-tryout', label: '30s Tryout' },
      { href: '../#en-capabilities', label: 'How It Works' },
      { href: '../#en-gallery', label: 'Worlds' },
      { href: '../#en-downloads', label: 'Download' },
      { href: '../#en-faq', label: 'FAQ' },
      { href: '../../', label: '中文', lang: 'zh-CN', syncDoc: true },
      { href: '../../ja/docs/', label: '日本語', lang: 'ja', syncDoc: true }
    ],
    quickCommands: [
      {
        group: 'Quick Actions',
        icon: 'download',
        title: 'Download Windows Desktop Installer (v0.9.2 · 6.2 MB)',
        summary: 'Direct download for nyairo-0.9.2-setup.exe (no admin rights required)',
        detail: 'Native Windows desktop companion app with guided onboarding, SmartScreen walkthrough notes, daily chat and live town state panels.',
        metaPills: ['v0.9.2', '~6.2 MB', 'No Admin Required', 'Windows 10 / 11'],
        ctaLabel: 'Download Installer →',
        badge: 'Download',
        run: () => {
          const a = document.createElement('a');
          a.href = '../../downloads/nyairo-0.9.2-setup.exe';
          a.download = 'nyairo-0.9.2-setup.exe';
          document.body.appendChild(a);
          a.click();
          a.remove();
        }
      },
      {
        group: 'Quick Actions',
        icon: 'terminal',
        title: 'Copy Linux / WSL One-Line Installer Command',
        summary: 'curl -fsSL https://nyairo.com/install.sh | bash',
        detail: 'Install and launch nyairo from Linux, macOS Terminal, or Windows WSL2 with automatic environment checks.',
        codePreview: 'curl -fsSL https://nyairo.com/install.sh | bash',
        metaPills: ['One-line script', 'Linux / macOS / WSL2'],
        ctaLabel: 'Copy Command →',
        badge: 'Copy',
        run: async () => {
          const ok = await writeClipboardText('curl -fsSL https://nyairo.com/install.sh | bash');
          showToast(ok ? I18N.en.cliCopiedToast : I18N.en.cliCopyFailToast);
        }
      },
      {
        group: 'Quick Actions',
        icon: 'theme',
        title: 'Toggle Light / Dark Theme',
        summary: 'Switch instantly between warm paper Light mode and Deep Charcoal Dark mode',
        detail: 'Switch between soft warm paper Light mode and deep charcoal Dark mode while keeping your chosen palette synced.',
        metaPills: ['Warm Paper Light', 'Deep Charcoal Dark', '6 Palettes Synced'],
        ctaLabel: 'Toggle Theme →',
        badge: 'Theme',
        run: () => {
          const cur = document.documentElement.getAttribute('data-theme') || 'light';
          switchTheme(cur === 'dark' ? 'light' : 'dark');
        }
      },
      {
        group: 'Quick Actions',
        icon: 'globe',
        title: 'Back to English Homepage (/en/)',
        summary: 'Return to the overview, 30s interactive tryout, and town showcase',
        detail: 'Jump back to the English landing page for visual previews, the 30-second live interactive sandbox, and quick downloads.',
        metaPills: ['English Home', '30s Tryout', 'Collage Preview'],
        ctaLabel: 'Open Homepage →',
        badge: 'Home',
        run: () => { location.href = '../'; }
      },
      {
        group: 'Quick Actions',
        icon: 'globe',
        title: 'Read This Page in 中文 (Chinese)',
        summary: 'Open the matching Chinese documentation chapter',
        detail: 'Open this exact documentation chapter in Simplified Chinese while keeping your active section anchor.',
        metaPills: ['简体中文', 'Syncs Chapter Anchor'],
        ctaLabel: 'Switch to 中文 →',
        badge: '中文',
        run: () => { location.href = `../../#${encodeURIComponent(getCurrentDocId())}`; }
      },
      {
        group: 'Quick Actions',
        icon: 'globe',
        title: 'Read This Page in 日本語 (Japanese)',
        summary: 'Open the matching Japanese documentation chapter',
        detail: 'Open this exact documentation chapter in Japanese while keeping your active section anchor.',
        metaPills: ['日本語', 'Syncs Chapter Anchor'],
        ctaLabel: 'Switch to 日本語 →',
        badge: 'JA',
        run: () => { location.href = `../../ja/docs/#${encodeURIComponent(getCurrentDocId())}`; }
      },
      {
        group: 'Popular Docs',
        icon: 'doc',
        docKey: 'windows',
        title: 'Install on Windows (SmartScreen & API Key Guide)',
        summary: 'Graphical installer steps, SmartScreen bypass, and DeepSeek / Ollama setup',
        ctaLabel: 'Open this chapter →',
        badge: 'Docs',
        href: '#windows'
      },
      {
        group: 'Popular Docs',
        icon: 'doc',
        docKey: 'desktop-guide',
        title: 'Desktop Client User Guide',
        summary: 'Room Stage 2D, Pocket Phone, 24h rhythms, 12 shop types, diff & co-reading, and suitcase backups',
        ctaLabel: 'Open this chapter →',
        badge: 'Desktop',
        href: '#desktop-guide'
      },
      {
        group: 'Popular Docs',
        icon: 'doc',
        docKey: 'world-editor',
        title: 'Map Editor, 7 Built-In Towns & Procedural Worlds',
        summary: 'Template-free procedural world generation, offline editing, and pack export',
        ctaLabel: 'Open this chapter →',
        badge: 'Worlds',
        href: '#world-editor'
      },
      {
        group: 'Popular Docs',
        icon: 'section',
        docKey: 'changelog',
        title: 'v0.9.2 Changelog & Release Notes',
        summary: '24h daily living, 5-act desire arc, evolving grove, and 50k budget guard',
        ctaLabel: 'Jump to release notes →',
        badge: 'NEW',
        href: '#changelog-v0-9-2'
      },
      {
        group: 'Popular Docs',
        icon: 'doc',
        docKey: 'weixin',
        title: 'Connect WeChat',
        summary: 'Link your digital companion to WeChat via QR code for daily chats and trips',
        ctaLabel: 'Open this chapter →',
        badge: 'Channel',
        href: '#weixin'
      },
      {
        group: 'Popular Docs',
        icon: 'doc',
        docKey: 'roadmap',
        title: 'Roadmap: Seasonal Evolution & Multi-Desktop',
        summary: 'Explore seasonal world shifts, macOS desktop plans, and runtime decoupling',
        ctaLabel: 'Open this chapter →',
        badge: 'Planned',
        href: '#roadmap'
      }
    ]
  },
  ja: {
    siteTitle: 'nyairo ドキュメント',
    docTitleSuffix: 'nyairo ドキュメント',
    homeUrl: '../',
    zhBase: '../../',
    otherDocsBase: '../../en/docs/',
    canonicalBase: 'https://nyairo.com/ja/docs/',
    homeLabel: 'ホーム',
    docsLabel: 'ドキュメント',
    defaultCategory: 'ドキュメント',
    openNavLabel: 'ナビゲーションとドキュメント目次を開く',
    closeNavLabel: 'ナビゲーションとドキュメント目次を閉じる',
    minRead: (mins, secs) => secs > 0 ? `約 ${mins} 分で読めます · ${secs} 項目` : `約 ${mins} 分で読めます`,
    mobileTocSummary: n => `このページの目次（${n} 項目）`,
    prevLabel: '前のページ',
    nextLabel: '次のページ',
    backHomeLabel: 'サイトトップへ',
    backHomeTitle: '← nyairo ホーム',
    restartLabel: '最初から読む',
    firstDocTitle: 'プロジェクト概要とコア機能 →',
    communityPrompt: '設定でつまずいた点やドキュメントの誤りがありましたら：',
    qqLabel: '公式 QQ グループ · 1126943805',
    qqTitle: 'クリックして公式 QQ グループ番号をコピー',
    copy: 'コピー',
    copiedBtn: 'コピー済 ✓',
    copiedShort: 'コピー済 ✓',
    copyManual: 'Ctrl+C でコピー',
    copySectionAria: 'このセクションへの直リンクをコピー',
    copySectionTitle: 'クリックしてセクションリンクをコピー',
    anchorCopied: '✓ コピー済',
    toggleToLight: 'ライトモードに切り替え',
    toggleToDark: 'ダークモードに切り替え',
    searchEmpty: q => `「<strong>${escapeHtml(q)}</strong>」に一致する項目が見つかりませんでした`,
    searchEmptySub: '別の短いキーワードにするか、下の定番項目をお試しください。',
    searchEmptyReset: '検索語をクリア',
    searchClearAria: '入力をクリア',
    searchClearTitle: 'クリア',
    searchQuickLabel: '定番:',
    searchQuickAria: '定番キーワード',
    searchCountDefault: n => `${n} 件のおすすめ`,
    searchCountMatches: n => `${n} 件の一致`,
    searchPreviewFallback: 'ドキュメントプレビュー',
    searchOutlineLabel: 'この章のセクション',
    searchOpenDocCta: 'この章を開く →',
    searchOpenSectionCta: 'セクションへ移動 →',
    searchRunActionCta: '今すぐ実行 →',
    searchChaptersStatus: n => `全 ${n} 章インデックス済み`,
    searchHotTopics: [
      { label: 'Windows', q: 'Windows' },
      { label: 'DeepSeek', q: 'DeepSeek' },
      { label: 'Ollama', q: 'Ollama' },
      { label: '街づくり', q: 'ワールド' },
      { label: 'WeChat', q: 'WeChat' },
      { label: 'SOUL.md', q: 'SOUL.md' },
      { label: '削除・データ', q: 'アンインストール' }
    ],
    badgeHeading: 'セクション',
    badgeDoc: 'チャプター',
    badgeGo: '移動',
    cliCopiedToast: 'Linux / WSL 導入コマンドをコピーしました',
    cliCopyFailToast: 'クリップボードにコピーできませんでした。導入手順から手動でコピーしてください',
    palettes: {
      'deep-sea-sakura': { light: '#f5efea', dark: '#0c0b0d', dayInk: '#122e8a', nightInk: '#f4c2d1', short: '深海', title: '深海 · 淡桜', index: '01 / 06' },
      'forest-mint': { light: '#f4f1ea', dark: '#0a0e0d', dayInk: '#164638', nightInk: '#a9dec6', short: '森林', title: '森林 · ミント', index: '02 / 06' },
      'burgundy-rosewood': { light: '#f7f1ee', dark: '#0d0a0c', dayInk: '#73142c', nightInk: '#e6b3bd', short: '深紅', title: '深紅 · ローズ', index: '03 / 06' },
      'iris-lilac': { light: '#f5f2f8', dark: '#0b0a10', dayInk: '#3e277a', nightInk: '#d5c3f8', short: '菖蒲', title: '菖蒲 · 紫', index: '04 / 06' },
      'glacier-porcelain': { light: '#f2f5f9', dark: '#0a0c10', dayInk: '#164b8a', nightInk: '#b6d8f8', short: '蒼碧', title: '蒼碧 · 氷青', index: '05 / 06' },
      'berry-peach': { light: '#faf4f5', dark: '#0e0b0c', dayInk: '#8f2d4b', nightInk: '#f8cad6', short: '苺緋', title: '苺緋 · 桃霧', index: '06 / 06' }
    },
    mobileHomeChips: [
      { href: '../', label: '← ホーム', primary: true },
      { href: '../#ja-preview', label: '実機画面' },
      { href: '../#ja-tryout', label: '30秒体験' },
      { href: '../#ja-how', label: '仕組み' },
      { href: '../#ja-capabilities', label: '機能一覧' },
      { href: '../#ja-gallery', label: '街と人物' },
      { href: '../#ja-downloads', label: 'ダウンロード' },
      { href: '../../', label: '中文', lang: 'zh-CN', syncDoc: true },
      { href: '../../en/docs/', label: 'English', lang: 'en', syncDoc: true }
    ],
    quickCommands: [
      {
        group: 'クイック操作',
        icon: 'download',
        title: 'Windows デスクトップ版インストーラを取得 (v0.9.2 · 6.2 MB)',
        summary: 'nyairo-0.9.2-setup.exe を直接ダウンロード（管理者権限不要）',
        detail: '初期設定ウィザードや SmartScreen 案内、日常の会話・外出ステータスパネルを備えた Windows ネイティブクライアントです。',
        metaPills: ['v0.9.2', '約 6.2 MB', '管理者権限不要', 'Windows 10 / 11'],
        ctaLabel: 'インストーラを取得 →',
        badge: '取得',
        run: () => {
          const a = document.createElement('a');
          a.href = '../../downloads/nyairo-0.9.2-setup.exe';
          a.download = 'nyairo-0.9.2-setup.exe';
          document.body.appendChild(a);
          a.click();
          a.remove();
        }
      },
      {
        group: 'クイック操作',
        icon: 'terminal',
        title: 'Linux / WSL ワンライン導入コマンドをコピー',
        summary: 'curl -fsSL https://nyairo.com/install.sh | bash',
        detail: 'Linux・macOS・Windows WSL2 のターミナルから依存チェック付きで簡単に導入・起動できる公式コマンドです。',
        codePreview: 'curl -fsSL https://nyairo.com/install.sh | bash',
        metaPills: ['ワンライン導入', 'Linux / macOS / WSL2'],
        ctaLabel: 'コマンドをコピー →',
        badge: 'コピー',
        run: async () => {
          const ok = await writeClipboardText('curl -fsSL https://nyairo.com/install.sh | bash');
          showToast(ok ? I18N.ja.cliCopiedToast : I18N.ja.cliCopyFailToast);
        }
      },
      {
        group: 'クイック操作',
        icon: 'theme',
        title: 'ライト / ダーク表示を切り替え',
        summary: '全体の配色テーマを即座に切り替えます',
        detail: '柔らかなミルクホワイト基調のライト表示と落ち着いたダーク表示を切り替え、選択中の 6 色パレットも自動で調和します。',
        metaPills: ['ライト表示', 'ダーク表示', '6 色パレット連動'],
        ctaLabel: '表示を切り替える →',
        badge: 'テーマ',
        run: () => {
          const cur = document.documentElement.getAttribute('data-theme') || 'light';
          switchTheme(cur === 'dark' ? 'light' : 'dark');
        }
      },
      {
        group: 'クイック操作',
        icon: 'globe',
        title: '日本語トップページへ戻る (/ja/)',
        summary: '実機プレビュー・30秒体験・ダウンロード案内ページを開きます',
        detail: '実機スクリーンショット、インストール不要の 30 秒対話体験、街並み紹介が見られる日本語公式サイトトップへ戻ります。',
        metaPills: ['日本語トップ', '30秒体験', '街並み紹介'],
        ctaLabel: 'トップページを開く →',
        badge: 'ホーム',
        run: () => { location.href = '../'; }
      },
      {
        group: 'クイック操作',
        icon: 'globe',
        title: 'このページを中国語版 (中文) で読む',
        summary: '対応する中国語版ドキュメントの同じ章を開きます',
        detail: '現在読んでいる章のアンカーを保ったまま、簡体字中国語ドキュメントへ切り替えます。',
        metaPills: ['簡体字中国語', '章アンカー引き継ぎ'],
        ctaLabel: '中国語版を開く →',
        badge: '中文',
        run: () => { location.href = `../../#${encodeURIComponent(getCurrentDocId())}`; }
      },
      {
        group: 'クイック操作',
        icon: 'globe',
        title: 'このページを英語版 (English) で読む',
        summary: '対応する英語版ドキュメントの同じ章を開きます',
        detail: '現在読んでいる章のアンカーを保ったまま、英語ドキュメントへ切り替えます。',
        metaPills: ['English', '章アンカー引き継ぎ'],
        ctaLabel: '英語版を開く →',
        badge: 'EN',
        run: () => { location.href = `../../en/docs/#${encodeURIComponent(getCurrentDocId())}`; }
      },
      {
        group: 'よく読まれるガイド',
        icon: 'doc',
        docKey: 'windows',
        title: 'Windows へのインストール（SmartScreen と API キー設定）',
        summary: 'インストーラ手順、SmartScreen 許可、DeepSeek / Ollama 設定ガイド',
        ctaLabel: 'この章を開く →',
        badge: '入門',
        href: '#windows'
      },
      {
        group: 'よく読まれるガイド',
        icon: 'doc',
        docKey: 'desktop-guide',
        title: 'デスクトップクライアント利用ガイド',
        summary: '部屋ライブキャンバス、ポケットスマホ、24時間リズム、12業種店舗と行差分比較',
        ctaLabel: 'この章を開く →',
        badge: 'デスクトップ',
        href: '#desktop-guide'
      },
      {
        group: 'よく読まれるガイド',
        icon: 'doc',
        docKey: 'world-editor',
        title: 'マップエディタ・7 つの街・完全ランダム生成ワールド',
        summary: 'テンプレートなしの専用タウン自動生成、間取り編集とエクスポート',
        ctaLabel: 'この章を開く →',
        badge: 'ワールド',
        href: '#world-editor'
      },
      {
        group: 'よく読まれるガイド',
        icon: 'section',
        docKey: 'changelog',
        title: 'v0.9.2 リリースノートと更新内容',
        summary: '24時間生活リズム、5幕の願望、進化する空き地、50k事前上限の更新内容',
        ctaLabel: '更新内容へ移動 →',
        badge: 'NEW',
        href: '#changelog-v0-9-2'
      },
      {
        group: 'よく読まれるガイド',
        icon: 'doc',
        docKey: 'weixin',
        title: 'WeChat 連携ガイド',
        summary: 'QR コードでスマホの WeChat と接続し、日常の会話や外出通知を受信',
        ctaLabel: 'この章を開く →',
        badge: '推奨',
        href: '#weixin'
      },
      {
        group: 'よく読まれるガイド',
        icon: 'doc',
        docKey: 'roadmap',
        title: '今後のロードマップ（季節の移ろいと macOS 対応）',
        summary: '四季イベント、初対面の出会い演出、macOS デスクトップ版の計画',
        ctaLabel: 'この章を開く →',
        badge: '計画中',
        href: '#roadmap'
      }
    ]
  }
};

const T = I18N[DOCS_LOCALE];
const PALETTE_ORDER = [
  'deep-sea-sakura',
  'forest-mint',
  'burgundy-rosewood',
  'iris-lilac',
  'glacier-porcelain',
  'berry-peach'
];
const PALETTE_META = T.palettes;

let paletteVtSeq = 0;
let activePaletteAnim = null;
let themeVtSeq = 0;
let activeThemeVt = null;
let paletteFeedbackTimers = { shuffle: null, star: null, sheen: null };
let syncHeaderLampFn = null;
let openSearchModalFn = null;
let closeSearchModalFn = null;
let pendingSearchOpen = false;
const layoutSyncFns = [];
let ANCHOR_TO_DOC_MAP = null;
let activeTocCleanup = null;
let lastLoadedDocId = null;
let SEARCH_INDEX = null;
let DOC_OUTLINES = {};

document.addEventListener('DOMContentLoaded', bootstrap);

function bootstrap() {
  initTheme();
  initPaletteDropdown();
  initLangDropdown();
  initHeaderPhysics();
  renderSidebar();
  initRouting();
  initCommandPalette();
  initMobileMenu();
  initBackToTop();
}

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
    const idealLeft = wrapRect.right - menuWidth;
    const minLeft = 12;
    const shiftX = idealLeft < minLeft ? Math.round(minLeft - idealLeft) : 0;
    menu.style.setProperty('--menu-shift-x', `${shiftX}px`);
  };

  const openMenu = () => {
    if (isOpen()) return;
    clampPaletteMenu();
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
    if (!wrap.contains(e.target)) closeMenu();
  });

  window.addEventListener('keydown', e => {
    if (e.key === 'Escape' && !menu.hidden) {
      closeMenu();
      btn.focus();
    }
  });
}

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

  const btnEl = document.getElementById('theme-toggle');
  if (btnEl) {
    btnEl.setAttribute('aria-pressed', next === 'light' ? 'true' : 'false');
    btnEl.setAttribute('title', next === 'dark' ? T.toggleToLight : T.toggleToDark);
  }

  document.querySelectorAll('#palette-menu [data-theme-pick]').forEach(modeBtn => {
    const active = modeBtn.getAttribute('data-theme-pick') === next;
    modeBtn.classList.toggle('is-active', active);
    modeBtn.setAttribute('aria-pressed', active ? 'true' : 'false');
  });
}

function initHeaderPhysics() {
  const nav = document.getElementById('header-nav');
  const hoverPill = document.getElementById('nav-hover-pill');
  const activeLamp = document.getElementById('nav-active-lamp');
  const progressBar = document.getElementById('scroll-progress-bar');
  const headerEl = document.querySelector('.site-header');
  const backTopBtn = document.getElementById('back-to-top');

  if (nav) {
    const links = Array.from(nav.querySelectorAll('.nav-link'));
    const syncActiveLamp = () => {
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
    };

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
  }

  let ticking = false;
  const onScrollFrame = () => {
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
  };

  window.addEventListener('scroll', () => {
    if (!ticking) {
      ticking = true;
      requestAnimationFrame(onScrollFrame);
    }
  }, { passive: true });
}

function renderSidebar() {
  const sidebarEl = document.getElementById('docs-sidebar');
  if (!sidebarEl || typeof DOCS_TREE === 'undefined') return;

  const chipsHtml = T.mobileHomeChips.map(c => {
    const cls = `sidebar-mobile-chip${c.primary ? ' primary' : ''}`;
    const langAttr = c.lang ? ` lang="${c.lang}"` : '';
    const syncAttr = c.syncDoc ? ' data-sync-doc="1"' : '';
    return `<a href="${escapeHtml(c.href)}" class="${cls}"${langAttr}${syncAttr}>${escapeHtml(c.label)}</a>`;
  }).join('');

  let html = `
    <div class="sidebar-mobile-home">
      <div class="sidebar-mobile-grid">
        ${chipsHtml}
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
    link.addEventListener('click', () => {
      sidebarEl.classList.remove('open');
      setMobileMenuState(false);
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

function getCurrentDocId() {
  const rawHash = location.hash.replace('#', '').trim();
  const urlParams = new URLSearchParams(location.search);
  const queryDoc = (urlParams.get('doc') || urlParams.get('p') || '').trim();
  return resolveDocAndAnchor(rawHash || queryDoc).docId;
}

function updateLangLinks(docId) {
  const encoded = encodeURIComponent(docId || 'intro');
  const zhLink = document.querySelector('#lang-menu a[lang="zh-CN"]');
  if (zhLink) zhLink.setAttribute('href', `${T.zhBase}#${encoded}`);

  const otherLang = DOCS_LOCALE === 'en' ? 'ja' : 'en';
  const otherLink = document.querySelector(`#lang-menu a[lang="${otherLang}"]`);
  if (otherLink) otherLink.setAttribute('href', `${T.otherDocsBase}#${encoded}`);

  document.querySelectorAll('#docs-sidebar .sidebar-mobile-chip[data-sync-doc]').forEach(chip => {
    const l = chip.getAttribute('lang');
    if (l === 'zh-CN') chip.setAttribute('href', `${T.zhBase}#${encoded}`);
    else if (l === otherLang) chip.setAttribute('href', `${T.otherDocsBase}#${encoded}`);
  });
}

function initRouting() {
  window.addEventListener('hashchange', () => routeHash());
  window.addEventListener('popstate', () => routeHash());
  routeHash();
}

function routeHash(autoCloseSidebar = true) {
  const urlParams = new URLSearchParams(location.search);
  const queryDoc = (urlParams.get('doc') || urlParams.get('p') || '').trim();
  const rawHash = location.hash.replace('#', '').trim();
  const wantsSearch = rawHash === 'search' && !queryDoc;
  const target = wantsSearch ? '' : (rawHash || queryDoc);

  if (wantsSearch || (rawHash && queryDoc)) {
    const cleanHash = wantsSearch ? '' : location.hash;
    history.replaceState(null, '', `${location.pathname}${cleanHash}`);
  }

  if (wantsSearch) {
    if (typeof openSearchModalFn === 'function') {
      requestAnimationFrame(() => openSearchModalFn());
    } else {
      pendingSearchOpen = true;
    }
    if (lastLoadedDocId) return;
  } else if (document.getElementById('search-modal')?.classList.contains('show') && typeof closeSearchModalFn === 'function') {
    closeSearchModalFn();
  }

  const { docId, anchor } = resolveDocAndAnchor(target);
  const navDocs = document.getElementById('nav-docs');
  const navRoadmap = document.getElementById('nav-roadmap');
  document.querySelectorAll('#header-nav .nav-link').forEach(n => n.classList.remove('active'));
  if (docId === 'roadmap' && navRoadmap) {
    navRoadmap.classList.add('active');
  } else if (navDocs) {
    navDocs.classList.add('active');
  }
  if (syncHeaderLampFn) requestAnimationFrame(syncHeaderLampFn);

  loadDoc(docId, anchor, autoCloseSidebar);
}

function updateCanonicalUrl(docId) {
  const link = document.getElementById('canonical-link') || document.querySelector('link[rel="canonical"]');
  if (!link) return;
  link.setAttribute('href', docId ? `${T.canonicalBase}${encodeURIComponent(docId)}/` : T.canonicalBase);
}

function loadDoc(docId, anchor = null, autoCloseSidebar = true) {
  if (typeof DOCS_CONTENT === 'undefined') return;
  const targetId = DOCS_CONTENT[docId] ? docId : 'intro';
  const doc = DOCS_CONTENT[targetId];
  const docChanged = lastLoadedDocId !== null && lastLoadedDocId !== targetId;
  lastLoadedDocId = targetId;

  document.title = `${doc.title} · ${T.docTitleSuffix}`;
  updateCanonicalUrl(targetId);
  updateLangLinks(targetId);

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

  let categoryName = T.defaultCategory;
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
  const charsPerMin = DOCS_LOCALE === 'ja' ? 420 : 1050;
  const readMins = Math.max(1, Math.round(plainLen / charsPerMin));
  const metaText = T.minRead(readMins, tocItems.length);

  const mobileTocHtml = tocItems.length > 1
    ? `<details class="mobile-toc-bar">
         <summary><span>${escapeHtml(T.mobileTocSummary(tocItems.length))}</span><span>▾</span></summary>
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
            <a href="${T.homeUrl}">${escapeHtml(T.homeLabel)}</a>
            <span>/</span>
            <a href="#intro">${escapeHtml(T.docsLabel)}</a>
            <span>/</span>
            <span class="crumb-cat">${escapeHtml(categoryName)}</span>
            <span>/</span>
            <span class="crumb-cur">${escapeHtml(doc.title)}</span>
          </div>
          <span class="doc-meta-pill">${escapeHtml(metaText)}</span>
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
        <span>${escapeHtml(T.communityPrompt)}</span>
        <div class="doc-community-links">
          <button type="button" class="doc-copy-qq" data-copy-qq="1126943805" title="${escapeHtml(T.qqTitle)}">
            <span>${escapeHtml(T.qqLabel)}</span>
            <span class="doc-qq-status">${escapeHtml(T.copy)}</span>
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
    ? `<a href="#${escapeHtml(prev.id)}" class="pager-btn pager-prev"><span class="pager-dir">${escapeHtml(T.prevLabel)}</span><span class="pager-title">← ${escapeHtml(prev.title)}</span></a>`
    : `<a href="${T.homeUrl}" class="pager-btn pager-prev pager-home"><span class="pager-dir">${escapeHtml(T.backHomeLabel)}</span><span class="pager-title">${escapeHtml(T.backHomeTitle)}</span></a>`;
  const nextHtml = next
    ? `<a href="#${escapeHtml(next.id)}" class="pager-btn pager-next"><span class="pager-dir">${escapeHtml(T.nextLabel)}</span><span class="pager-title">${escapeHtml(next.title)} →</span></a>`
    : `<a href="#intro" class="pager-btn pager-next pager-home"><span class="pager-dir">${escapeHtml(T.restartLabel)}</span><span class="pager-title">${escapeHtml(T.firstDocTitle)}</span></a>`;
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
    if (clickLockId && Date.now() < clickLockUntil) return;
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
      btn.textContent = ok ? T.copiedBtn : T.copyManual;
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
        st.textContent = T.copiedShort;
        setTimeout(() => {
          st.textContent = T.copy;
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
    btn.setAttribute('aria-label', T.copySectionAria);
    btn.setAttribute('title', T.copySectionTitle);
    btn.textContent = '#';
    btn.addEventListener('click', async () => {
      history.replaceState(null, '', `#${id}`);
      const shareUrl = `${location.origin}${location.pathname}#${id}`;
      await writeClipboardText(shareUrl);
      btn.textContent = T.anchorCopied;
      btn.classList.add('is-copied');
      setTimeout(() => {
        btn.textContent = '#';
        btn.classList.remove('is-copied');
      }, 1600);
    });
    h.appendChild(btn);
  });
}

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
    const docCategory = doc.category || T.defaultCategory;
    const summary = doc.summary || '';
    const rawHtml = doc.content || '';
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
  if (idx === -1) return escapeHtml(text.slice(0, 76));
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
    clearBtn.setAttribute('aria-label', T.searchClearAria);
    clearBtn.title = T.searchClearTitle;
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

  quickBar.innerHTML = `
    <div class="search-quick-chips has-glider" role="group" aria-label="${escapeHtml(T.searchQuickAria)}">
      <span class="sqc-hover-pill" aria-hidden="true"></span>
      <span class="sqc-glider" aria-hidden="true"></span>
      <span class="search-quick-label">${escapeHtml(T.searchQuickLabel)}</span>
      ${T.searchHotTopics.map(t => `<button type="button" class="search-topic-chip" data-search-q="${escapeHtml(t.q)}">${escapeHtml(t.label)}</button>`).join('')}
    </div>
    <span id="search-count-pill" class="search-count-pill"></span>
  `;
  const quickChipsEl = quickBar.querySelector('.search-quick-chips');
  const sqcHoverPill = quickBar.querySelector('.sqc-hover-pill');
  const sqcGlider = quickBar.querySelector('.sqc-glider');
  const countPillEl = document.getElementById('search-count-pill');
  const footerStatusEl = document.getElementById('search-footer-status');
  if (footerStatusEl && typeof DOCS_CONTENT !== 'undefined') {
    footerStatusEl.textContent = T.searchChaptersStatus(Object.keys(DOCS_CONTENT).length);
  }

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

  function lockBodyScroll() {
    const sbw = Math.max(0, window.innerWidth - document.documentElement.clientWidth);
    document.documentElement.style.overflowY = 'hidden';
    document.body.style.overflow = 'hidden';
    if (sbw > 0) document.body.style.paddingRight = `${sbw}px`;
  }

  function unlockBodyScroll() {
    document.documentElement.style.overflowY = '';
    document.body.style.overflow = '';
    document.body.style.paddingRight = '';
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
    const kickerText = item.category || outline?.category || item.group || item.badge || T.searchPreviewFallback;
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
        <div class="sp-outline-label">${escapeHtml(T.searchOutlineLabel)}</div>
        <div class="sp-outline-chips">
          ${subSections.map(s => `<button type="button" class="sp-outline-chip" data-jump-href="#${escapeHtml(s.anchor)}" title="${escapeHtml(s.heading)}">${escapeHtml(s.heading)}</button>`).join('')}
        </div>
      </div>
    ` : '';

    const ctaText = item.ctaLabel || (item.sectionTitle ? T.searchOpenSectionCta : (item.href ? T.searchOpenDocCta : T.searchRunActionCta));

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
  }

  function closeModal(restoreFocus = true, immediateUnlock = false) {
    if (!backdrop.classList.contains('show')) return;
    if (immediateUnlock) unlockBodyScroll();
    const finish = () => {
      unlockBodyScroll();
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
    const titleHtml = escapeHtml(item.title);
    const summaryHtml = item.snippetHtml || escapeHtml(item.summary || '');
    const badgeClass = isQuery ? 'seg-chip seg-chip-muted' : 'seg-chip';
    return `
      <button type="button" class="search-result-item${idx === focusIdx ? ' is-focused' : ''}" data-cidx="${idx}">
        <span class="sri-icon" aria-hidden="true">${getSearchItemIcon(item.icon)}</span>
        <span class="sri-main">
          <span class="search-result-title">
            <span class="sri-title-text">${titleHtml}</span>
            <span class="${badgeClass}">${escapeHtml(item.badge || T.badgeGo)}</span>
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
      currentActions = T.quickCommands.slice();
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
      updateCountPill(T.searchCountDefault(currentActions.length));
      bindResultEvents();
      syncResultGlider(true);
      if (!preserveFocus) animateResultsCascade();
      renderPreview('', !preserveFocus);
      return;
    }

    T.quickCommands.forEach(cmd => {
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
        badge: entry.subTitle ? T.badgeHeading : T.badgeDoc,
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
            <div class="ses-title">${T.searchEmpty(rawQuery)}</div>
            <div class="ses-sub">${escapeHtml(T.searchEmptySub)}</div>
            <div class="ses-chips">
              ${T.searchHotTopics.slice(0, 5).map(t => `<button type="button" class="search-topic-chip" data-empty-q="${escapeHtml(t.q)}">${escapeHtml(t.label)}</button>`).join('')}
            </div>
            <button type="button" class="ses-reset-btn" id="search-empty-reset">${escapeHtml(T.searchEmptyReset)}</button>
          </div>
        `;
      });
      updateCountPill(T.searchCountMatches(0));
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
    updateCountPill(T.searchCountMatches(currentActions.length));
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

function setMobileMenuState(open) {
  const btn = document.getElementById('mobile-toggle');
  if (btn) {
    btn.setAttribute('aria-expanded', String(open));
    btn.setAttribute('aria-label', open ? T.closeNavLabel : T.openNavLabel);
  }
  const backdrop = document.getElementById('sidebar-backdrop');
  if (backdrop) backdrop.classList.toggle('show', open);
}

function initMobileMenu() {
  const toggleBtn = document.getElementById('mobile-toggle');
  const sidebarEl = document.getElementById('docs-sidebar');
  const backdrop = document.getElementById('sidebar-backdrop');
  if (!toggleBtn || !sidebarEl) return;

  const close = () => {
    sidebarEl.classList.remove('open');
    setMobileMenuState(false);
  };

  toggleBtn.addEventListener('click', e => {
    e.stopPropagation();
    const isOpening = !sidebarEl.classList.contains('open');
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
      const docEl = document.getElementById('doc-container');
      if (docEl) {
        docEl.setAttribute('tabindex', '-1');
        docEl.focus();
      }
    });
  }
}

function isEditableTarget(el) {
  if (!el || !el.tagName) return false;
  const tag = el.tagName.toLowerCase();
  return tag === 'input' || tag === 'textarea' || tag === 'select' || !!el.isContentEditable;
}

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
