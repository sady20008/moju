(function () {
  const cfg = window.SITE_CONFIG || {};
  const t = cfg.t || {};

  const toggle = document.getElementById('nav-toggle');
  const nav = document.getElementById('main-nav');
  if (toggle && nav) {
    toggle.addEventListener('click', () => nav.classList.toggle('open'));
  }

  window.showToast = function (title, body) {
    const el = document.getElementById('toast');
    if (!el) return;
    el.innerHTML = `<strong>${title}</strong>${body ? '<br><span>' + body + '</span>' : ''}`;
    el.classList.remove('hidden');
    clearTimeout(window._toastTimer);
    window._toastTimer = setTimeout(() => el.classList.add('hidden'), 4000);
  };

  window.playNotifSound = function () {
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const o = ctx.createOscillator();
      const g = ctx.createGain();
      o.type = 'sine';
      o.frequency.value = 880;
      g.gain.value = 0.15;
      o.connect(g);
      g.connect(ctx.destination);
      o.start();
      g.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.35);
      o.stop(ctx.currentTime + 0.4);
    } catch (e) {}
  };

  window.showLocalNotif = function (title, body, url) {
    if (!('Notification' in window) || Notification.permission !== 'granted') return;
    try {
      if (localStorage.getItem('notif_sound') !== '0') {
        window.playNotifSound();
      }
      const n = new Notification(title || 'Moju', {
        body: body || '',
        icon: '/static/img/icon-192.png',
        badge: '/static/img/icon-192.png',
        tag: 'moju-deal-' + Date.now(),
        renotify: true,
        silent: false,
      });
      n.onclick = function () {
        window.focus();
        if (url) location.href = url;
        n.close();
      };
    } catch (e) {}
  };

  const banner = document.getElementById('notif-banner');
  const enableBtn = document.getElementById('notif-enable-btn');
  const laterBtn = document.getElementById('notif-later-btn');
  const headerBtn = document.getElementById('notif-header-btn');
  const notifLabel = document.getElementById('notif-label');
  const LATER_KEY = 'notif_later_until';
  const SUBSCRIBED_KEY = 'notif_subscribed';
  const WELCOME_KEY = 'notif_welcome_sent';
  const SUB_ID_KEY = 'onesignal_sub_id';

  function isIOS() {
    return /iPad|iPhone|iPod/.test(navigator.userAgent) ||
      (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  }

  function isStandalone() {
    return window.matchMedia('(display-mode: standalone)').matches ||
      window.navigator.standalone === true;
  }

  function isNotifOn() {
    return localStorage.getItem(SUBSCRIBED_KEY) === '1' &&
      !!localStorage.getItem(SUB_ID_KEY) &&
      typeof Notification !== 'undefined' &&
      Notification.permission === 'granted';
  }

  function updateNotifUI(on) {
    if (notifLabel) {
      notifLabel.textContent = on ? (t.notifications_on || 'On') : (t.notifications_off || 'Enable');
    }
    if (headerBtn) headerBtn.classList.toggle('active', !!on);
  }

  function shouldShowBanner() {
    if (!cfg.onesignalAppId) return false;
    if (isNotifOn()) {
      updateNotifUI(true);
      return false;
    }
    if (typeof Notification !== 'undefined' && Notification.permission === 'denied') {
      updateNotifUI(false);
      return false;
    }
    const later = localStorage.getItem(LATER_KEY);
    if (later && Date.now() < parseInt(later, 10)) return false;
    return true;
  }

  function showBanner() {
    if (banner && shouldShowBanner()) banner.classList.remove('hidden');
  }
  function hideBanner() {
    if (banner) banner.classList.add('hidden');
  }

  if (laterBtn) {
    laterBtn.addEventListener('click', () => {
      localStorage.setItem(LATER_KEY, String(Date.now() + 24 * 60 * 60 * 1000));
      hideBanner();
    });
  }

  function whenOneSignalReady(cb) {
    if (window.__oneSignalReady && window.OneSignal) {
      cb(window.OneSignal);
      return;
    }
    document.addEventListener('onesignal-ready', () => {
      if (window.OneSignal) cb(window.OneSignal);
    }, { once: true });
    let tries = 0;
    const iv = setInterval(() => {
      tries += 1;
      if (window.OneSignal && window.__oneSignalReady) {
        clearInterval(iv);
        cb(window.OneSignal);
      } else if (tries > 60) {
        clearInterval(iv);
      }
    }, 200);
  }

  async function waitForSubscriptionId(OneSignal, maxMs) {
    const start = Date.now();
    while (Date.now() - start < maxMs) {
      try {
        const id = OneSignal.User && OneSignal.User.PushSubscription && OneSignal.User.PushSubscription.id;
        const opted = OneSignal.User && OneSignal.User.PushSubscription && OneSignal.User.PushSubscription.optedIn;
        if (id) return { id: id, optedIn: !!opted };
      } catch (_) {}
      await new Promise((r) => setTimeout(r, 400));
    }
    try {
      const id = OneSignal.User && OneSignal.User.PushSubscription && OneSignal.User.PushSubscription.id;
      return { id: id || null, optedIn: !!(OneSignal.User && OneSignal.User.PushSubscription && OneSignal.User.PushSubscription.optedIn) };
    } catch (_) {
      return { id: null, optedIn: false };
    }
  }

  async function sendWelcome(subscriptionId) {
    if (!subscriptionId) return;
    if (localStorage.getItem(WELCOME_KEY) === '1') return;
    try {
      const res = await fetch('/api/push/welcome', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ subscription_id: subscriptionId }),
      });
      const data = await res.json().catch(() => ({}));
      if (data.ok) localStorage.setItem(WELCOME_KEY, '1');
    } catch (e) {
      console.warn('welcome failed', e);
    }
  }

  async function ensureOneSignalSubscription() {
    if (!cfg.onesignalAppId) {
      alert('OneSignal غير مضبوط على السيرفر');
      return false;
    }

    if (isIOS() && !isStandalone()) {
      alert(
        'على الآيفون:\n1) Safari → مشاركة → إضافة إلى الشاشة الرئيسية\n2) افتح من الأيقونة\n3) فعّل الإشعارات من داخل التطبيق'
      );
      return false;
    }

    if (!('serviceWorker' in navigator) || !('PushManager' in window)) {
      alert('هذا المتصفح لا يدعم إشعارات الويب. جرّب Chrome على أندرويد.');
      return false;
    }

    return new Promise((resolve) => {
      whenOneSignalReady(async (OneSignal) => {
        try {
          // Request permission
          let perm = Notification.permission;
          if (perm !== 'granted') {
            try {
              await OneSignal.Notifications.requestPermission();
            } catch (e) {
              perm = await Notification.requestPermission();
            }
            perm = Notification.permission;
          }

          if (perm !== 'granted') {
            if (window.showToast) window.showToast(t.notifications_denied || 'تم رفض الإشعارات');
            resolve(false);
            return;
          }

          // Opt in
          try {
            await OneSignal.User.PushSubscription.optIn();
          } catch (e) {
            console.warn('optIn error', e);
          }

          const { id, optedIn } = await waitForSubscriptionId(OneSignal, 8000);
          console.log('[OneSignal] subscription', id, 'optedIn', optedIn);

          if (!id) {
            // Clear false-positive local state
            localStorage.removeItem(SUBSCRIBED_KEY);
            localStorage.removeItem(SUB_ID_KEY);
            updateNotifUI(false);
            alert(
              'تم منح الإذن لكن OneSignal لم يسجّل الجهاز.\n' +
              'جرّب: امسح بيانات الموقع، أعد تحميل الصفحة، وتأكد أن SITE_URL في Railway = رابط الموقع بالضبط.\n' +
              'وفي OneSignal → Web: Site URL = نفس الرابط.'
            );
            resolve(false);
            return;
          }

          localStorage.setItem(SUBSCRIBED_KEY, '1');
          localStorage.setItem(SUB_ID_KEY, id);
          updateNotifUI(true);

          if (window.showLocalNotif) {
            window.showLocalNotif(
              t.notifications_enabled || 'تم تفعيل الإشعارات',
              t.enable_notifications_msg || 'هتوصلك العروض الجديدة فور ظهورها',
              '/'
            );
          }
          if (window.showToast) {
            window.showToast(t.notifications_enabled || 'تم تفعيل الإشعارات بنجاح ✓');
          }

          await sendWelcome(id);
          resolve(true);
        } catch (e) {
          console.error('subscribe failed', e);
          localStorage.removeItem(SUBSCRIBED_KEY);
          localStorage.removeItem(SUB_ID_KEY);
          updateNotifUI(false);
          alert('فشل الاشتراك: ' + (e && e.message ? e.message : e));
          resolve(false);
        }
      });
    });
  }

  async function disableNotifications() {
    localStorage.removeItem(SUBSCRIBED_KEY);
    localStorage.removeItem(SUB_ID_KEY);
    updateNotifUI(false);
    try {
      whenOneSignalReady(async (OneSignal) => {
        try {
          await OneSignal.User.PushSubscription.optOut();
        } catch (_) {}
      });
    } catch (_) {}
  }

  let notifBusy = false;

  async function toggleNotifications() {
    if (notifBusy) return;
    notifBusy = true;
    if (headerBtn) headerBtn.disabled = true;
    if (enableBtn) enableBtn.disabled = true;
    try {
      if (isNotifOn()) {
        await disableNotifications();
        if (window.showToast) window.showToast(t.notifications_off || 'الإشعارات مغلقة');
        return;
      }
      const ok = await ensureOneSignalSubscription();
      if (ok) {
        hideBanner();
        if (window.playNotifSound) window.playNotifSound();
      }
    } catch (e) {
      console.error(e);
      if (window.showToast) window.showToast('خطأ في تفعيل الإشعارات');
    } finally {
      notifBusy = false;
      if (headerBtn) headerBtn.disabled = false;
      if (enableBtn) enableBtn.disabled = false;
    }
  }

  if (enableBtn) enableBtn.addEventListener('click', toggleNotifications);
  if (headerBtn) headerBtn.addEventListener('click', toggleNotifications);

  // Re-validate stored subscription on load
  if (localStorage.getItem(SUBSCRIBED_KEY) === '1' && localStorage.getItem(SUB_ID_KEY)) {
    updateNotifUI(true);
    whenOneSignalReady(async (OneSignal) => {
      const { id } = await waitForSubscriptionId(OneSignal, 5000);
      if (id) {
        localStorage.setItem(SUB_ID_KEY, id);
      } else if (Notification.permission !== 'granted') {
        localStorage.removeItem(SUBSCRIBED_KEY);
        localStorage.removeItem(SUB_ID_KEY);
        updateNotifUI(false);
      }
    });
  } else {
    updateNotifUI(false);
  }

  setTimeout(showBanner, 1500);

  const params = new URLSearchParams(location.search);
  const highlight = params.get('highlight');
  if (highlight) {
    setTimeout(() => {
      const card = document.querySelector(`.product-card[data-id="${highlight}"]`);
      if (card) {
        card.classList.add('highlight');
        card.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
    }, 300);
  }
})();
