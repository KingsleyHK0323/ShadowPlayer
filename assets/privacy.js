// OpenAI-Codex_consent
(() => {
  "use strict";
  const key = "shadowplayer-consent";
  const defaults = { preferences: false, fonts: false };
  const strings = {
    en: [
      "Your privacy choices",
      "We store your decision in this browser. Optional settings can remember your language and theme or load fonts from Google, which receives your IP address.",
      "Cookies and storage", "Accept all", "Reject optional", "Customize", "Remember language and theme",
      "Load Google Fonts", "Save choices", "Cancel",
      "Browser storage is unavailable. Optional features are off for this page. Clear this site's data to remove any earlier choice.",
      "Dismiss"
    ],
    "zh-Hant": [
      "你的私隱選擇",
      "瀏覽器會儲存你的決定。你可選擇記住語言與主題，或載入 Google 字型。載入字型時，Google 會收到你的 IP 位址。",
      "Cookie 與儲存方式", "接受全部", "拒絕非必要項目", "自訂偏好", "記住語言與主題",
      "載入 Google 字型", "儲存選擇", "取消",
      "瀏覽器無法儲存設定。此頁已停用選用功能。如要移除先前的選擇，請清除此網站的資料。",
      "關閉"
    ],
    ja: [
      "プライバシー設定",
      "選択内容をこのブラウザーに保存します。言語とテーマの記憶、Google フォントの読み込みは任意です。フォントの読み込み時に IP アドレスが Google に送信されます。",
      "Cookie とストレージ", "すべて許可", "任意項目を拒否", "設定を変更", "言語とテーマを記憶する",
      "Google フォントを読み込む", "設定を保存", "キャンセル",
      "ブラウザーに保存できません。このページの任意機能は無効です。以前の選択を削除するには、このサイトのデータを消去してください。",
      "閉じる"
    ],
    ko: [
      "개인정보 설정",
      "선택 사항을 이 브라우저에 저장합니다. 언어와 테마를 기억하거나 Google 글꼴을 불러오도록 선택할 수 있습니다. 글꼴을 불러오면 Google에 IP 주소가 전송됩니다.",
      "쿠키 및 저장소", "모두 허용", "선택 항목 거부", "직접 설정", "언어 및 테마 기억",
      "Google 글꼴 불러오기", "선택 사항 저장", "취소",
      "브라우저에 저장할 수 없어 이 페이지의 선택 기능을 껐습니다. 이전 선택을 삭제하려면 이 사이트의 데이터를 지우세요.",
      "닫기"
    ],
    fr: [
      "Vos choix de confidentialité",
      "Ce navigateur conserve votre décision. Vous pouvez mémoriser la langue et le thème ou charger les polices de Google. Dans ce cas, Google reçoit votre adresse IP.",
      "Cookies et stockage", "Tout accepter", "Refuser les options", "Personnaliser", "Mémoriser la langue et le thème",
      "Charger Google Fonts", "Enregistrer mes choix", "Annuler",
      "Stockage indisponible. Les options sont désactivées sur cette page. Effacez les données du site pour supprimer un choix antérieur.",
      "Fermer"
    ],
    de: [
      "Ihre Datenschutzeinstellungen",
      "Ihre Entscheidung wird in diesem Browser gespeichert. Sie können Sprache und Design speichern oder Schriftarten von Google laden. Dabei erhält Google Ihre IP-Adresse.",
      "Cookies und Speicher", "Alle akzeptieren", "Optionale ablehnen", "Anpassen", "Sprache und Design speichern",
      "Google Fonts laden", "Auswahl speichern", "Abbrechen",
      "Der Browserspeicher ist nicht verfügbar. Optionale Funktionen sind auf dieser Seite deaktiviert. Löschen Sie die Websitedaten, um frühere Entscheidungen zu entfernen.",
      "Schließen"
    ],
    es: [
      "Tus opciones de privacidad",
      "Guardamos tu decisión en este navegador. Puedes recordar el idioma y el tema o cargar fuentes de Google. Al cargar las fuentes, Google recibe tu dirección IP.",
      "Cookies y almacenamiento", "Aceptar todo", "Rechazar lo opcional", "Personalizar", "Recordar el idioma y el tema",
      "Cargar Google Fonts", "Guardar opciones", "Cancelar",
      "El almacenamiento no está disponible. Las funciones opcionales están desactivadas en esta página. Borra los datos del sitio para eliminar decisiones anteriores.",
      "Cerrar"
    ],
    "pt-BR": [
      "Suas escolhas de privacidade",
      "Salvamos sua decisão neste navegador. Você pode salvar o idioma e o tema ou carregar fontes do Google. Ao carregar as fontes, o Google recebe seu endereço IP.",
      "Cookies e armazenamento", "Aceitar tudo", "Recusar opcionais", "Personalizar", "Lembrar idioma e tema",
      "Carregar Google Fonts", "Salvar escolhas", "Cancelar",
      "O armazenamento está indisponível. Os recursos opcionais estão desativados nesta página. Limpe os dados do site para remover escolhas anteriores.",
      "Fechar"
    ],
    it: [
      "Le tue scelte sulla privacy",
      "Salviamo la tua decisione in questo browser. Puoi memorizzare lingua e tema o caricare i caratteri di Google. Quando li carichi, Google riceve il tuo indirizzo IP.",
      "Cookie e archiviazione", "Accetta tutto", "Rifiuta le opzioni facoltative", "Personalizza", "Memorizza lingua e tema",
      "Carica Google Fonts", "Salva le scelte", "Annulla",
      "Archiviazione non disponibile. Le funzioni facoltative sono disattivate su questa pagina. Cancella i dati del sito per rimuovere le scelte precedenti.",
      "Chiudi"
    ],
    ru: [
      "Настройки конфиденциальности",
      "Ваш выбор сохраняется в этом браузере. Можно запомнить язык и тему или загрузить шрифты Google. При загрузке шрифтов Google получает ваш IP-адрес.",
      "Файлы cookie и хранилище", "Принять всё", "Отклонить необязательные", "Настроить", "Запомнить язык и тему",
      "Загружать шрифты Google", "Сохранить выбор", "Отмена",
      "Хранилище браузера недоступно. Дополнительные функции на этой странице отключены. Чтобы удалить прежние настройки, очистите данные сайта.",
      "Закрыть"
    ],
    pl: [
      "Ustawienia prywatności",
      "Zapisujemy Twój wybór w tej przeglądarce. Możesz zapamiętać język i motyw lub pobrać czcionki Google. Podczas pobierania czcionek Google otrzymuje Twój adres IP.",
      "Pliki cookie i pamięć", "Zaakceptuj wszystko", "Odrzuć opcjonalne", "Dostosuj", "Zapamiętaj język i motyw",
      "Wczytaj czcionki Google", "Zapisz wybór", "Anuluj",
      "Pamięć przeglądarki jest niedostępna. Funkcje opcjonalne na tej stronie są wyłączone. Aby usunąć wcześniejszy wybór, wyczyść dane witryny.",
      "Zamknij"
    ],
    tr: [
      "Gizlilik tercihleriniz",
      "Kararınızı bu tarayıcıda saklarız. Dil ve temayı hatırlamayı veya Google yazı tiplerini yüklemeyi seçebilirsiniz. Yazı tipleri yüklendiğinde Google IP adresinizi alır.",
      "Çerezler ve depolama", "Tümünü kabul et", "İsteğe bağlı olanları reddet", "Özelleştir", "Dili ve temayı hatırla",
      "Google yazı tiplerini yükle", "Tercihleri kaydet", "İptal",
      "Tarayıcı depolama alanı kullanılamıyor. Bu sayfadaki isteğe bağlı özellikler kapatıldı. Önceki tercihi kaldırmak için site verilerini temizleyin.",
      "Kapat"
    ],
    ar: [
      "خيارات الخصوصية",
      "نحفظ قرارك في هذا المتصفح. يمكنك اختيار تذكّر اللغة والمظهر أو تحميل خطوط Google. عند تحميل الخطوط، تتلقى Google عنوان IP الخاص بك.",
      "ملفات تعريف الارتباط والتخزين", "قبول الكل", "رفض الخيارات غير الضرورية", "تخصيص", "تذكّر اللغة والمظهر",
      "تحميل خطوط Google", "حفظ الخيارات", "إلغاء",
      "مساحة تخزين المتصفح غير متاحة. تم تعطيل الميزات الاختيارية في هذه الصفحة. امسح بيانات الموقع لإزالة أي اختيار سابق.",
      "إغلاق"
    ],
    hi: [
      "आपकी गोपनीयता के विकल्प",
      "हम आपका निर्णय इस ब्राउज़र में सहेजते हैं। आप भाषा और थीम याद रखने या Google के फ़ॉन्ट लोड करने का विकल्प चुन सकते हैं। फ़ॉन्ट लोड करने पर Google को आपका आईपी पता मिलता है।",
      "कुकी और स्टोरेज", "सभी स्वीकार करें", "वैकल्पिक सुविधाएँ अस्वीकार करें", "पसंद तय करें", "भाषा और थीम याद रखें",
      "Google फ़ॉन्ट लोड करें", "विकल्प सहेजें", "रद्द करें",
      "ब्राउज़र का स्टोरेज उपलब्ध नहीं है। इस पेज की वैकल्पिक सुविधाएँ बंद हैं। पुराना चयन हटाने के लिए इस साइट का डेटा मिटाएँ।",
      "बंद करें"
    ],
    id: [
      "Pilihan privasi Anda",
      "Keputusan Anda disimpan di peramban ini. Anda dapat memilih untuk mengingat bahasa dan tema atau memuat font dari Google. Saat font dimuat, Google menerima alamat IP Anda.",
      "Cookie dan penyimpanan", "Terima semua", "Tolak yang opsional", "Sesuaikan", "Ingat bahasa dan tema",
      "Muat Google Fonts", "Simpan pilihan", "Batal",
      "Penyimpanan peramban tidak tersedia. Fitur opsional dinonaktifkan di halaman ini. Hapus data situs untuk menghapus pilihan sebelumnya.",
      "Tutup"
    ],
    th: [
      "ตัวเลือกความเป็นส่วนตัว",
      "เราเก็บการตัดสินใจไว้ในเบราว์เซอร์นี้ คุณเลือกให้จดจำภาษาและธีมหรือโหลดแบบอักษรจาก Google ได้ เมื่อโหลดแบบอักษร Google จะได้รับที่อยู่ IP ของคุณ",
      "คุกกี้และพื้นที่จัดเก็บ", "ยอมรับทั้งหมด", "ปฏิเสธส่วนที่ไม่จำเป็น", "ปรับแต่ง", "จดจำภาษาและธีม",
      "โหลดแบบอักษรจาก Google", "บันทึกตัวเลือก", "ยกเลิก",
      "ไม่สามารถใช้พื้นที่จัดเก็บของเบราว์เซอร์ได้ จึงปิดฟีเจอร์เสริมในหน้านี้ ล้างข้อมูลเว็บไซต์เพื่อลบตัวเลือกเดิม",
      "ปิด"
    ],
    vi: [
      "Lựa chọn về quyền riêng tư",
      "Chúng tôi lưu lựa chọn của bạn trong trình duyệt này. Bạn có thể chọn ghi nhớ ngôn ngữ và giao diện hoặc tải phông chữ từ Google. Khi tải phông chữ, Google nhận được địa chỉ IP của bạn.",
      "Cookie và bộ nhớ", "Chấp nhận tất cả", "Từ chối mục không thiết yếu", "Tùy chỉnh", "Ghi nhớ ngôn ngữ và giao diện",
      "Tải Google Fonts", "Lưu lựa chọn", "Hủy",
      "Không thể dùng bộ nhớ trình duyệt. Các tính năng tùy chọn đã tắt trên trang này. Hãy xóa dữ liệu trang web để bỏ lựa chọn trước đây.",
      "Đóng"
    ],
    "zh-Hans": [
      "你的隐私选择",
      "浏览器会保存你的决定。你可以选择记住语言和主题，或加载 Google 字体。加载字体时，Google 会收到你的 IP 地址。",
      "Cookie 与存储方式", "全部接受", "拒绝非必要项目", "自定义偏好", "记住语言和主题",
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
