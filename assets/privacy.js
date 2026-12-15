// OpenAI-Codex_consent
(() => {
  "use strict";
  const key = "shadowplayer-consent";
  const defaults = { preferences: false, fonts: false };
  const strings = {
    en: [
      "Your privacy choices",
      "We store your decision in this browser. Preferences can remember your language, theme and home panel. Google Fonts is a separate choice and sends your IP address to Google.",
      "Cookies and storage", "Accept all", "Reject optional", "Customize", "Remember language, theme and home panel",
      "Load Google Fonts", "Save choices", "Cancel",
      "Browser storage is unavailable. Optional features are off for this page. Clear this site's data to remove any earlier choice.",
      "Dismiss"
    ],
    "zh-Hant": [
      "你的私隱選擇",
      "瀏覽器會儲存你的決定。偏好設定可記住語言、主題與首頁面板。Google 字型須另行選擇，載入時 Google 會收到你的 IP 位址。",
      "Cookie 與儲存方式", "接受全部", "拒絕非必要項目", "自訂偏好", "記住語言、主題與首頁面板",
      "載入 Google 字型", "儲存選擇", "取消",
      "瀏覽器無法儲存設定。此頁已停用選用功能。如要移除先前的選擇，請清除此網站的資料。",
      "關閉"
    ],
    ja: [
      "プライバシー設定",
      "選択内容をこのブラウザーに保存します。言語、テーマ、ホームのパネルを記憶できます。Google フォントは別の選択で、読み込み時に IP アドレスが Google に送信されます。",
      "Cookie とストレージ", "すべて許可", "任意項目を拒否", "設定を変更", "言語、テーマ、ホームのパネルを記憶する",
      "Google フォントを読み込む", "設定を保存", "キャンセル",
      "ブラウザーに保存できません。このページの任意機能は無効です。以前の選択を削除するには、このサイトのデータを消去してください。",
      "閉じる"
    ],
    ko: [
      "개인정보 설정",
      "선택 사항을 이 브라우저에 저장합니다. 언어, 테마, 홈 패널을 기억할 수 있습니다. Google 글꼴은 별도로 선택하며, 불러오면 Google에 IP 주소가 전송됩니다.",
      "쿠키 및 저장소", "모두 허용", "선택 항목 거부", "직접 설정", "언어, 테마 및 홈 패널 기억",
      "Google 글꼴 불러오기", "선택 사항 저장", "취소",
      "브라우저에 저장할 수 없어 이 페이지의 선택 기능을 껐습니다. 이전 선택을 삭제하려면 이 사이트의 데이터를 지우세요.",
      "닫기"
    ],
    fr: [
      "Vos choix de confidentialité",
      "Ce navigateur conserve votre décision. Les préférences peuvent mémoriser la langue, le thème et le panneau d’accueil. Les polices Google sont un choix séparé et transmettent votre adresse IP à Google.",
      "Cookies et stockage", "Tout accepter", "Refuser les options", "Personnaliser", "Mémoriser la langue, le thème et le panneau d’accueil",
      "Charger Google Fonts", "Enregistrer mes choix", "Annuler",
      "Stockage indisponible. Les options sont désactivées sur cette page. Effacez les données du site pour supprimer un choix antérieur.",
      "Fermer"
    ],
    de: [
      "Ihre Datenschutzeinstellungen",
      "Ihre Entscheidung wird in diesem Browser gespeichert. Die Einstellungen können Sprache, Design und das Startseiten-Panel merken. Google Fonts ist eine separate Auswahl und übermittelt Ihre IP-Adresse an Google.",
      "Cookies und Speicher", "Alle akzeptieren", "Optionale ablehnen", "Anpassen", "Sprache, Design und Startseiten-Panel merken",
      "Google Fonts laden", "Auswahl speichern", "Abbrechen",
      "Der Browserspeicher ist nicht verfügbar. Optionale Funktionen sind auf dieser Seite deaktiviert. Löschen Sie die Websitedaten, um frühere Entscheidungen zu entfernen.",
      "Schließen"
    ],
    es: [
      "Tus opciones de privacidad",
      "Guardamos tu decisión en este navegador. Las preferencias pueden recordar el idioma, el tema y el panel de inicio. Las fuentes de Google se eligen por separado y envían tu dirección IP a Google.",
      "Cookies y almacenamiento", "Aceptar todo", "Rechazar lo opcional", "Personalizar", "Recordar el idioma, el tema y el panel de inicio",
      "Cargar Google Fonts", "Guardar opciones", "Cancelar",
      "El almacenamiento no está disponible. Las funciones opcionales están desactivadas en esta página. Borra los datos del sitio para eliminar decisiones anteriores.",
      "Cerrar"
    ],
    "pt-BR": [
      "Suas escolhas de privacidade",
      "Salvamos sua decisão neste navegador. As preferências podem lembrar idioma, tema e painel inicial. As fontes do Google são uma escolha separada e enviam seu endereço IP ao Google.",
      "Cookies e armazenamento", "Aceitar tudo", "Recusar opcionais", "Personalizar", "Lembrar idioma, tema e painel inicial",
      "Carregar Google Fonts", "Salvar escolhas", "Cancelar",
      "O armazenamento está indisponível. Os recursos opcionais estão desativados nesta página. Limpe os dados do site para remover escolhas anteriores.",
      "Fechar"
    ],
    it: [
      "Le tue scelte sulla privacy",
      "Salviamo la tua decisione in questo browser. Le preferenze possono ricordare lingua, tema e pannello iniziale. I caratteri Google sono una scelta separata e inviano il tuo indirizzo IP a Google.",
      "Cookie e archiviazione", "Accetta tutto", "Rifiuta le opzioni facoltative", "Personalizza", "Memorizza lingua, tema e pannello iniziale",
      "Carica Google Fonts", "Salva le scelte", "Annulla",
      "Archiviazione non disponibile. Le funzioni facoltative sono disattivate su questa pagina. Cancella i dati del sito per rimuovere le scelte precedenti.",
      "Chiudi"
    ],
    ru: [
      "Настройки конфиденциальности",
      "Ваш выбор сохраняется в этом браузере. Настройки могут запомнить язык, тему и панель главной страницы. Шрифты Google выбираются отдельно и передают Google ваш IP-адрес.",
      "Файлы cookie и хранилище", "Принять всё", "Отклонить необязательные", "Настроить", "Запомнить язык, тему и панель главной страницы",
      "Загружать шрифты Google", "Сохранить выбор", "Отмена",
      "Хранилище браузера недоступно. Дополнительные функции на этой странице отключены. Чтобы удалить прежние настройки, очистите данные сайта.",
      "Закрыть"
    ],
    pl: [
      "Ustawienia prywatności",
      "Zapisujemy Twój wybór w tej przeglądarce. Preferencje mogą zapamiętać język, motyw i panel strony głównej. Czcionki Google wybiera się osobno i przekazują one Google Twój adres IP.",
      "Pliki cookie i pamięć", "Zaakceptuj wszystko", "Odrzuć opcjonalne", "Dostosuj", "Zapamiętaj język, motyw i panel strony głównej",
      "Wczytaj czcionki Google", "Zapisz wybór", "Anuluj",
      "Pamięć przeglądarki jest niedostępna. Funkcje opcjonalne na tej stronie są wyłączone. Aby usunąć wcześniejszy wybór, wyczyść dane witryny.",
      "Zamknij"
    ],
    tr: [
      "Gizlilik tercihleriniz",
      "Kararınızı bu tarayıcıda saklarız. Tercihler dil, tema ve ana sayfa panelini hatırlayabilir. Google yazı tipleri ayrı bir seçimdir ve IP adresinizi Google'a gönderir.",
      "Çerezler ve depolama", "Tümünü kabul et", "İsteğe bağlı olanları reddet", "Özelleştir", "Dili, temayı ve ana sayfa panelini hatırla",
      "Google yazı tiplerini yükle", "Tercihleri kaydet", "İptal",
      "Tarayıcı depolama alanı kullanılamıyor. Bu sayfadaki isteğe bağlı özellikler kapatıldı. Önceki tercihi kaldırmak için site verilerini temizleyin.",
      "Kapat"
    ],
    ar: [
      "خيارات الخصوصية",
      "نحفظ قرارك في هذا المتصفح. يمكن للتفضيلات تذكّر اللغة والمظهر ولوحة الصفحة الرئيسية. خطوط Google خيار منفصل وترسل عنوان IP الخاص بك إلى Google.",
      "ملفات تعريف الارتباط والتخزين", "قبول الكل", "رفض الخيارات غير الضرورية", "تخصيص", "تذكّر اللغة والمظهر ولوحة الصفحة الرئيسية",
      "تحميل خطوط Google", "حفظ الخيارات", "إلغاء",
      "مساحة تخزين المتصفح غير متاحة. تم تعطيل الميزات الاختيارية في هذه الصفحة. امسح بيانات الموقع لإزالة أي اختيار سابق.",
      "إغلاق"
    ],
    hi: [
      "आपकी गोपनीयता के विकल्प",
      "हम आपका निर्णय इस ब्राउज़र में सहेजते हैं। प्राथमिकताएँ भाषा, थीम और होम पैनल याद रख सकती हैं। Google फ़ॉन्ट अलग विकल्प हैं और आपका आईपी पता Google को भेजते हैं।",
      "कुकी और स्टोरेज", "सभी स्वीकार करें", "वैकल्पिक सुविधाएँ अस्वीकार करें", "पसंद तय करें", "भाषा, थीम और होम पैनल याद रखें",
      "Google फ़ॉन्ट लोड करें", "विकल्प सहेजें", "रद्द करें",
      "ब्राउज़र का स्टोरेज उपलब्ध नहीं है। इस पेज की वैकल्पिक सुविधाएँ बंद हैं। पुराना चयन हटाने के लिए इस साइट का डेटा मिटाएँ।",
      "बंद करें"
    ],
    id: [
      "Pilihan privasi Anda",
      "Keputusan Anda disimpan di peramban ini. Preferensi dapat mengingat bahasa, tema, dan panel beranda. Font Google adalah pilihan terpisah dan mengirim alamat IP Anda ke Google.",
      "Cookie dan penyimpanan", "Terima semua", "Tolak yang opsional", "Sesuaikan", "Ingat bahasa, tema, dan panel beranda",
      "Muat Google Fonts", "Simpan pilihan", "Batal",
      "Penyimpanan peramban tidak tersedia. Fitur opsional dinonaktifkan di halaman ini. Hapus data situs untuk menghapus pilihan sebelumnya.",
      "Tutup"
    ],
    th: [
      "ตัวเลือกความเป็นส่วนตัว",
      "เราเก็บการตัดสินใจไว้ในเบราว์เซอร์นี้ การตั้งค่าจดจำภาษา ธีม และแผงหน้าแรกได้ แบบอักษร Google เป็นตัวเลือกแยกและส่งที่อยู่ IP ของคุณไปยัง Google",
      "คุกกี้และพื้นที่จัดเก็บ", "ยอมรับทั้งหมด", "ปฏิเสธส่วนที่ไม่จำเป็น", "ปรับแต่ง", "จดจำภาษา ธีม และแผงหน้าแรก",
      "โหลดแบบอักษรจาก Google", "บันทึกตัวเลือก", "ยกเลิก",
      "ไม่สามารถใช้พื้นที่จัดเก็บของเบราว์เซอร์ได้ จึงปิดฟีเจอร์เสริมในหน้านี้ ล้างข้อมูลเว็บไซต์เพื่อลบตัวเลือกเดิม",
      "ปิด"
    ],
    vi: [
      "Lựa chọn về quyền riêng tư",
      "Chúng tôi lưu lựa chọn của bạn trong trình duyệt này. Tùy chọn có thể ghi nhớ ngôn ngữ, giao diện và bảng trang chủ. Phông chữ Google là lựa chọn riêng và gửi địa chỉ IP của bạn đến Google.",
      "Cookie và bộ nhớ", "Chấp nhận tất cả", "Từ chối mục không thiết yếu", "Tùy chỉnh", "Ghi nhớ ngôn ngữ, giao diện và bảng trang chủ",
      "Tải Google Fonts", "Lưu lựa chọn", "Hủy",
      "Không thể dùng bộ nhớ trình duyệt. Các tính năng tùy chọn đã tắt trên trang này. Hãy xóa dữ liệu trang web để bỏ lựa chọn trước đây.",
      "Đóng"
    ],
    "zh-Hans": [
      "你的隐私选择",
      "浏览器会保存你的决定。偏好设置可记住语言、主题和首页面板。Google 字体需要单独选择，加载时会将你的 IP 地址发送给 Google。",
      "Cookie 与存储方式", "全部接受", "拒绝非必要项目", "自定义偏好", "记住语言、主题和首页面板",
      "加载 Google 字体", "保存选择", "取消",
      "浏览器无法保存设置。此页已停用可选功能。要移除之前的选择，请清除此网站的数据。",
      "关闭"
    ]
  };

  function readChoice() {
    try {
      const value = JSON.parse(localStorage.getItem(key));
      if (value?.version === 1 && typeof value.preferences === "boolean" && typeof value.fonts === "boolean") return value;
    } catch { /* Missing, malformed or inaccessible storage never grants permission. */ }
    return null;
  }

  let choice = readChoice();
  let fontLink;
  window.shadowPrivacy = Object.freeze({
    get preferences() { return choice?.preferences === true; }
  });
  function updateFonts() {
    if (choice?.fonts && !fontLink) {
      fontLink = document.createElement("link");
      fontLink.rel = "stylesheet";
      fontLink.referrerPolicy = "no-referrer";
      fontLink.href = "https://fonts.googleapis.com/css2?family=Chivo:wght@400..700&family=Chivo+Mono:wght@400..500&display=swap";
      document.head.append(fontLink);
    } else if (!choice?.fonts && fontLink) {
      fontLink.remove();
      fontLink = null;
    }
  }
  updateFonts();

  function init() {
    const panel = document.createElement("section");
    panel.className = "sp-privacy";
    panel.setAttribute("aria-labelledby", "sp-privacy-title");
    panel.innerHTML = `
      <div class="sp-privacy-inner">
        <div>
          <h2 id="sp-privacy-title" tabindex="-1"></h2>
          <p><span></span> <a href="legal.html#cookies"></a></p>
        </div>
        <div class="sp-privacy-actions">
          <button type="button"></button>
          <button type="button"></button>
          <button type="button" aria-expanded="false" aria-controls="sp-privacy-options"></button>
        </div>
        <div id="sp-privacy-options" hidden>
          <label><input type="checkbox"><span></span></label>
          <label><input type="checkbox"><span></span></label>
          <button type="button"></button>
          <button type="button"></button>
        </div>
        <div class="sp-privacy-error" hidden><span role="alert"></span> <button type="button"></button></div>
      </div>`;
    const labels = panel.querySelectorAll("h2, span, a, button");
    const [title, , , accept, reject, customize, , , save, cancel, , dismiss] = labels;
    const [preferences, fonts] = panel.querySelectorAll("input");
    const options = panel.querySelector("#sp-privacy-options");
    const error = panel.querySelector(".sp-privacy-error");
    let opener;
    function translate() {
      const language = document.documentElement.lang;
      panel.lang = Object.hasOwn(strings, language) ? language : "en";
      panel.dir = panel.lang === "ar" ? "rtl" : "ltr";
      labels.forEach((label, i) => { label.textContent = strings[panel.lang][i]; });
    }
    function expand(open) {
      options.hidden = !open;
      customize.setAttribute("aria-expanded", String(open));
      preferences.checked = !!choice?.preferences;
      fonts.checked = !!choice?.fonts;
    }
    function close() {
      const restore = opener || (panel.contains(document.activeElement) && document.querySelector("header a"));
      panel.hidden = true;
      opener = null;
      restore?.focus?.();
    }
    function apply(next) {
      try {
        // Revoke the old grant before writing any replacement.
        localStorage.removeItem(key);
        for (const id of ["locale", "theme"]) {
          const storageKey = "shadowplayer-" + id;
          const value = document.getElementById(id + "-select")?.value;
          if (!next.preferences) localStorage.removeItem(storageKey);
          else if (value) localStorage.setItem(storageKey, value);
        }
        if (!next.preferences) localStorage.removeItem("shadowplayer-home-panel");
        localStorage.setItem(key, JSON.stringify({ version: 1, ...next }));
        choice = next;
      } catch {
        choice = null;
        updateFonts();
        error.hidden = false;
        expand(false);
        dismiss.focus();
        return;
      }
      updateFonts();
      window.dispatchEvent(new Event("shadowplayer:preferenceschange"));
      close();
    }
    function cancelChanges() {
      if (opener) close();
      else {
        expand(false);
        customize.focus();
      }
    }
    accept.onclick = () => apply({ preferences: true, fonts: true });
    reject.onclick = () => apply(defaults);
    save.onclick = () => apply({ preferences: preferences.checked, fonts: fonts.checked });
    customize.onclick = () => expand(options.hidden);
    cancel.onclick = cancelChanges;
    dismiss.onclick = close;
    panel.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && (opener || !options.hidden)) cancelChanges();
    });
    translate();
    panel.hidden = !!choice;
    const header = document.querySelector("header");
    if (header) header.after(panel);
    else document.body.prepend(panel);
    document.querySelectorAll("[data-privacy-settings]").forEach((button) => {
      button.hidden = false;
      button.addEventListener("click", () => {
        opener = button;
        error.hidden = true;
        expand(true);
        panel.hidden = false;
        title.focus({ preventScroll: true });
        panel.scrollIntoView({ block: "start" });
      });
    });
    window.addEventListener("shadowplayer:localechange", translate);
    window.addEventListener("storage", (event) => {
      if (event.key !== key && event.key !== null) return;
      choice = readChoice();
      updateFonts();
      if (choice) close();
      else {
        expand(false);
        panel.hidden = false;
      }
    });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init, { once: true });
  else init();
})();
