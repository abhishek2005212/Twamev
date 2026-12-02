(function () {
  "use strict";

  const CART_KEY = "tvamev_basket_v2";
  const body = document.body;

  const CFG = {
    isAuth: body.dataset.authenticated === "true",
    userEmail: body.dataset.userEmail || "",
    userName: body.dataset.userName || "",
    loginUrl: body.dataset.loginUrl || "/login/",
    orderApi: body.dataset.orderApi || "/api/orders/",
    couponApi: body.dataset.couponApi || "/api/coupon/",
    codEnabled: body.dataset.codEnabled !== "false",
    upiReady: body.dataset.upiReady === "true",
    upiId: body.dataset.upiId || "",
    freeShipping: parseFloat(body.dataset.freeShipping || "999") || 999,
    deliveryCharge: parseFloat(body.dataset.deliveryCharge || "79") || 79,
  };

  let cart = [];
  let appliedCoupon = null; // { code, discount, description }
  let savedAddresses = [];

  // ==================================================
  // UTILITIES
  // ==================================================

  function esc(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatINR(amount) {
    return "₹" + Math.round(Number(amount) || 0).toLocaleString("en-IN");
  }

  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    if (meta && meta.content && meta.content !== "NOTPROVIDED") {
      return meta.content;
    }
    const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : "";
  }

  function showToast(msg) {
    const container = document.getElementById("tv-toast-container");
    if (!container) return;
    const el = document.createElement("div");
    el.className = "tv-toast";
    el.textContent = msg;
    container.appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      el.style.transition = "opacity 0.25s ease";
      setTimeout(() => el.remove(), 260);
    }, 2600);
  }

  // ==================================================
  // LOADING SCREEN (Fast Fade + Safety Fallback)
  // ==================================================

  function hidePreloader() {
    const el = document.getElementById("tv-preloader");
    if (el && !el.classList.contains("is-hidden")) {
      el.classList.add("is-hidden");
    }
  }

  if (document.readyState === "complete") {
    hidePreloader();
  } else {
    window.addEventListener("load", () => setTimeout(hidePreloader, 180));
    setTimeout(hidePreloader, 2200);
  }

  // ==================================================
  // STORAGE (Cart Persistence)
  // ==================================================

  function loadCart() {
    try {
      const raw = localStorage.getItem(CART_KEY);
      const parsed = raw ? JSON.parse(raw) : [];
      cart = Array.isArray(parsed) ? parsed.filter((i) => i && i.id && i.qty > 0) : [];
    } catch {
      cart = [];
    }
  }

  function saveCart() {
    try {
      localStorage.setItem(CART_KEY, JSON.stringify(cart));
    } catch {
      // Ignore storage quota errors
    }
  }

  function getSubtotal() {
    return cart.reduce((sum, item) => sum + Number(item.price) * Number(item.qty), 0);
  }

  function getTotalCount() {
    return cart.reduce((sum, item) => sum + Number(item.qty), 0);
  }

  function getTotals() {
    const subtotal = getSubtotal();
    const discount = appliedCoupon ? Math.min(Number(appliedCoupon.discount) || 0, subtotal) : 0;
    const afterDiscount = Math.max(0, subtotal - discount);
    const delivery = subtotal === 0 ? 0 : afterDiscount >= CFG.freeShipping ? 0 : CFG.deliveryCharge;
    const total = afterDiscount + delivery;
    return { subtotal, discount, delivery, total };
  }

  // ==================================================
  // CART ACTIONS (Global API for All Pages)
  // ==================================================

  function addItem(product, qty = 1, openDrawer = false) {
    const id = parseInt(product.id, 10);
    const addQty = Math.max(1, parseInt(qty, 10) || 1);
    const maxStock = parseInt(product.stock, 10) || 50;
    if (!id) return;

    const existing = cart.find((i) => i.id === id);
    if (existing) {
      existing.qty = Math.min(maxStock, Math.min(50, existing.qty + addQty));
    } else {
      cart.push({
        id,
        name: String(product.name || "Pooja Item"),
        price: Number(product.price) || 0,
        image: String(product.image || ""),
        slug: String(product.slug || ""),
        stock: maxStock,
        qty: Math.min(maxStock, addQty),
      });
    }

    appliedCoupon = null;
    saveCart();
    renderCart();
    showToast(`Added "${product.name}" to your basket`);
    if (openDrawer) openCartDrawer("cart");
  }

  function updateQty(id, delta) {
    const item = cart.find((i) => i.id === id);
    if (!item) return;
    item.qty += delta;
    if (item.qty <= 0) {
      cart = cart.filter((i) => i.id !== id);
    } else {
      item.qty = Math.min(item.stock || 50, Math.min(50, item.qty));
    }
    appliedCoupon = null;
    saveCart();
    renderCart();
  }

  function removeItem(id) {
    cart = cart.filter((i) => i.id !== id);
    appliedCoupon = null;
    saveCart();
    renderCart();
  }

  // ==================================================
  // DRAWER CONTROLS (Mobile Menu & Cart/Checkout)
  // ==================================================

  const menuDrawer = document.getElementById("tv-mobile-drawer");
  const menuBackdrop = document.getElementById("tv-menu-backdrop");
  const cartDrawer = document.getElementById("tv-cart-drawer");
  const cartBackdrop = document.getElementById("tv-cart-backdrop");

  function setMenuOpen(open) {
    if (!menuDrawer || !menuBackdrop) return;
    menuDrawer.classList.toggle("is-open", open);
    menuDrawer.setAttribute("aria-hidden", String(!open));
    menuBackdrop.hidden = !open;
    body.style.overflow = open ? "hidden" : "";
  }

  function showDrawerStep(step) {
    const cartStep = document.getElementById("tv-cart-step");
    const checkoutStep = document.getElementById("tv-checkout-step");
    const cartFoot = document.getElementById("tv-cart-foot");
    const title = document.getElementById("tv-cart-title");

    if (step === "checkout") {
      if (cart.length === 0) {
        showToast("Your basket is empty.");
        step = "cart";
      }
    }

    if (step === "checkout") {
      if (cartStep) cartStep.hidden = true;
      if (cartFoot) cartFoot.hidden = true;
      if (checkoutStep) checkoutStep.hidden = false;
      if (title) title.textContent = "Secure Checkout";

      const loginBtn = document.getElementById("tv-checkout-login-btn");
      if (loginBtn) {
        const ret = window.location.pathname + "?open_checkout=1";
        loginBtn.href = `${CFG.loginUrl}?next=${encodeURIComponent(ret)}`;
      }
      renderCheckoutSummary();
      syncPaymentUI();
    } else {
      if (cartStep) cartStep.hidden = false;
      if (checkoutStep) checkoutStep.hidden = true;
      if (cartFoot) cartFoot.hidden = cart.length === 0;
      if (title) title.textContent = "Your Pooja Basket";
    }
  }

  function openCartDrawer(step = "cart") {
    if (!cartDrawer || !cartBackdrop) return;
    renderCart();
    showDrawerStep(step);
    cartDrawer.classList.add("is-open");
    cartDrawer.setAttribute("aria-hidden", "false");
    cartBackdrop.hidden = false;
    body.style.overflow = "hidden";
  }

  function closeCartDrawer() {
    if (!cartDrawer || !cartBackdrop) return;
    cartDrawer.classList.remove("is-open");
    cartDrawer.setAttribute("aria-hidden", "true");
    cartBackdrop.hidden = true;
    body.style.overflow = "";
  }

  // ==================================================
  // RENDER CART & CHECKOUT SUMMARY
  // ==================================================

  function renderCart() {
    const badge = document.getElementById("tv-cart-badge");
    const itemsEl = document.getElementById("tv-cart-items");
    const emptyEl = document.getElementById("tv-cart-empty");
    const footEl = document.getElementById("tv-cart-foot");
    const subtotalEl = document.getElementById("tv-cart-subtotal");
    const shipEl = document.getElementById("tv-shipping-progress");

    const count = getTotalCount();
    const subtotal = getSubtotal();

    if (badge) badge.textContent = String(count);
    if (subtotalEl) subtotalEl.textContent = formatINR(subtotal);

    if (!itemsEl || !emptyEl) return;

    if (cart.length === 0) {
      itemsEl.innerHTML = "";
      emptyEl.hidden = false;
      if (footEl) footEl.hidden = true;
      if (shipEl) shipEl.hidden = true;
      return;
    }

    emptyEl.hidden = true;
    const checkoutStep = document.getElementById("tv-checkout-step");
    if (footEl && (!checkoutStep || checkoutStep.hidden)) {
      footEl.hidden = false;
    }

    if (shipEl) {
      shipEl.hidden = false;
      if (subtotal >= CFG.freeShipping) {
        shipEl.innerHTML = `<strong>Free Delivery unlocked</strong> on your sacred order!`;
      } else {
        const left = CFG.freeShipping - subtotal;
        shipEl.innerHTML = `Add <strong>${formatINR(left)}</strong> more for <strong>Free Delivery</strong>`;
      }
    }

    itemsEl.innerHTML = cart
      .map((item) => {
        const thumb = item.image
          ? `<img src="${esc(item.image)}" alt="${esc(item.name)}" loading="lazy" />`
          : `<span>ॐ</span>`;
        return `
          <div class="tv-cart-item">
            <div class="tv-cart-thumb">${thumb}</div>
            <div>
              <div class="tv-cart-item-title">${esc(item.name)}</div>
              <div class="tv-cart-item-price">${formatINR(item.price)} &times; ${item.qty} = <strong>${formatINR(item.price * item.qty)}</strong></div>
              <div class="tv-qty-row">
                <div class="tv-qty-ctrl">
                  <button type="button" data-cart-dec="${item.id}" aria-label="Decrease quantity">&minus;</button>
                  <span>${item.qty}</span>
                  <button type="button" data-cart-inc="${item.id}" aria-label="Increase quantity">+</button>
                </div>
                <button type="button" class="tv-remove-btn" data-cart-del="${item.id}">Remove</button>
              </div>
            </div>
          </div>
        `;
      })
      .join("");
  }

  function renderCheckoutSummary() {
    const box = document.getElementById("tv-checkout-summary");
    if (!box) return;
    const t = getTotals();
    const couponLabel = appliedCoupon ? ` (${esc(appliedCoupon.code)})` : "";
    box.innerHTML = `
      <div class="tv-sum-row"><span>Items (${getTotalCount()})</span><span>${formatINR(t.subtotal)}</span></div>
      ${t.discount > 0 ? `<div class="tv-sum-row" style="color:#246A45;"><span>Coupon${couponLabel}</span><span>&minus;${formatINR(t.discount)}</span></div>` : ""}
      <div class="tv-sum-row"><span>Delivery</span><span>${t.delivery === 0 ? "FREE" : formatINR(t.delivery)}</span></div>
      <div class="tv-sum-row tv-sum-total"><span>Total Payable</span><span>${formatINR(t.total)}</span></div>
    `;
  }

  // ==================================================
  // SAVED ADDRESS PICKER (Flipkart-Style)
  // ==================================================

  function fillAddressForm(addr) {
    const map = {
      "co-name": addr.full_name,
      "co-phone": addr.phone,
      "co-address": addr.address,
      "co-city": addr.city,
      "co-state": addr.state,
      "co-pincode": addr.pincode,
    };
    Object.keys(map).forEach((id) => {
      const el = document.getElementById(id);
      if (el && map[id] != null) el.value = map[id];
    });
  }

  function initSavedAddresses() {
    const scriptEl = document.getElementById("tvamev-saved-addresses");
    const wrap = document.getElementById("tv-saved-addr-wrap");
    const list = document.getElementById("tv-saved-addr-list");
    if (!scriptEl || !wrap || !list) return;

    try {
      savedAddresses = JSON.parse(scriptEl.textContent) || [];
    } catch {
      savedAddresses = [];
    }

    if (!savedAddresses.length) return;
    wrap.hidden = false;

    list.innerHTML = savedAddresses
      .map((a, idx) => {
        const badge = a.is_default ? " (Default)" : "";
        return `
          <button type="button" class="tv-addr-pick ${idx === 0 ? "is-selected" : ""}" data-addr-idx="${idx}">
            <strong>${esc(a.full_name)}${badge} &bull; ${esc(a.phone)}</strong>
            <small>${esc(a.address)}, ${esc(a.city)}, ${esc(a.state)} - ${esc(a.pincode)}</small>
          </button>
        `;
      })
      .join("");

    // Pre-fill default address automatically
    fillAddressForm(savedAddresses[0]);

    list.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-addr-idx]");
      if (!btn) return;
      const idx = parseInt(btn.dataset.addrIdx, 10);
      const picked = savedAddresses[idx];
      if (!picked) return;
      list.querySelectorAll(".tv-addr-pick").forEach((b) => b.classList.remove("is-selected"));
      btn.classList.add("is-selected");
      fillAddressForm(picked);
    });
  }

  // ==================================================
  // PAYMENT UI (COD + UPI QR/UTR)
  // ==================================================

  function syncPaymentUI() {
    const panel = document.getElementById("tv-upi-panel");
    const selected = document.querySelector('input[name="payment_method"]:checked');
    if (!panel || !selected) return;
    panel.hidden = selected.value !== "UPI_QR";
  }

  // ==================================================
  // COUPON APPLY (Backend Verified)
  // ==================================================

  async function applyCoupon() {
    const input = document.getElementById("co-coupon-input");
    const msgEl = document.getElementById("co-coupon-msg");
    if (!input || !msgEl) return;

    const code = input.value.trim().toUpperCase();
    if (!code) {
      msgEl.className = "tv-coupon-msg is-err";
      msgEl.textContent = "Please enter a coupon code.";
      return;
    }

    msgEl.className = "tv-coupon-msg";
    msgEl.textContent = "Checking coupon...";

    try {
      const res = await fetch(CFG.couponApi, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken(),
        },
        body: JSON.stringify({ code, subtotal: getSubtotal() }),
      });
      const data = await res.json();
      if (!res.ok || !data.valid) {
        appliedCoupon = null;
        msgEl.className = "tv-coupon-msg is-err";
        msgEl.textContent = data.error || "Invalid coupon code.";
      } else {
        appliedCoupon = {
          code: data.code,
          discount: data.discount,
          description: data.description,
        };
        msgEl.className = "tv-coupon-msg is-ok";
        msgEl.textContent = `${data.code} applied — ${data.description}`;
      }
      renderCheckoutSummary();
    } catch {
      msgEl.className = "tv-coupon-msg is-err";
      msgEl.textContent = "Could not verify coupon. Please try again.";
    }
  }

  // ==================================================
  // CHECKOUT SUBMISSION (Secure Django POST)
  // ==================================================

  async function submitCheckout(e) {
    e.preventDefault();
    const errBox = document.getElementById("tv-checkout-error");
    const btn = document.getElementById("tv-place-order-btn");

    const showErr = (text) => {
      if (errBox) {
        errBox.textContent = text;
        errBox.hidden = false;
      }
    };

    if (errBox) errBox.hidden = true;
    if (!cart.length) {
      showErr("Your basket is empty.");
      return;
    }

    const fullName = (document.getElementById("co-name")?.value || "").trim();
    const phone = (document.getElementById("co-phone")?.value || "").trim();
    const pincode = (document.getElementById("co-pincode")?.value || "").trim();
    const address = (document.getElementById("co-address")?.value || "").trim();
    const city = (document.getElementById("co-city")?.value || "").trim();
    const state = (document.getElementById("co-state")?.value || "").trim();
    const note = (document.getElementById("co-note")?.value || "").trim();
    const saveAddress = Boolean(document.getElementById("co-save-addr")?.checked);

    const paymentInput = document.querySelector('input[name="payment_method"]:checked');
    const paymentMethod = paymentInput ? paymentInput.value : "COD";
    const utr = (document.getElementById("co-utr")?.value || "").trim();

    if (fullName.length < 3) return showErr("Please enter your full name.");
    if (!/^[6-9]\d{9}$/.test(phone)) return showErr("Please enter a valid 10-digit Indian mobile number.");
    if (!/^\d{6}$/.test(pincode)) return showErr("Please enter a valid 6-digit PIN code.");
    if (address.length < 8 || !city || !state) return showErr("Please complete your full delivery address.");
    if (paymentMethod === "UPI_QR" && !/^[A-Za-z0-9\-_]{10,35}$/.test(utr)) {
      return showErr("Please enter your valid 12-digit UPI UTR / Transaction Reference ID.");
    }

    const payload = {
      customer: {
        full_name: fullName,
        phone,
        email: CFG.userEmail,
        street_address: address,
        city,
        state,
        pincode,
        note,
        save_address: saveAddress,
      },
      items: cart.map((i) => ({ product_id: i.id, quantity: i.qty })),
      pricing: {
        coupon_code: appliedCoupon ? appliedCoupon.code : "",
      },
      payment_method: paymentMethod,
      upi_transaction_id: paymentMethod === "UPI_QR" ? utr : "",
    };

    if (btn) {
      btn.disabled = true;
      btn.textContent = "Placing Order...";
    }

    try {
      const res = await fetch(CFG.orderApi, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken(),
        },
        body: JSON.stringify(payload),
      });
      const data = await res.json();

      if (res.status === 401 && data.login_required) {
        const ret = window.location.pathname + "?open_checkout=1";
        window.location.href = `${CFG.loginUrl}?next=${encodeURIComponent(ret)}`;
        return;
      }

      if (!res.ok || !data.success) {
        showErr(data.error || "Could not place order. Please check your details.");
        if (btn) {
          btn.disabled = false;
          btn.textContent = "Place Order Securely";
        }
        return;
      }

      // Clear basket and redirect to verified Django order confirmation
      cart = [];
      appliedCoupon = null;
      saveCart();
      window.location.href = data.redirect_url || `/order-confirmation/?order=${encodeURIComponent(data.order_number)}`;
    } catch {
      showErr("Network error while placing order. Please try again.");
      if (btn) {
        btn.disabled = false;
        btn.textContent = "Place Order Securely";
      }
    }
  }

  // ==================================================
  // EVENT BINDINGS
  // ==================================================

  document.addEventListener("DOMContentLoaded", () => {
    loadCart();
    renderCart();
    initSavedAddresses();

    // Header Search Toggle
    const searchToggle = document.getElementById("tv-search-toggle");
    const searchBar = document.getElementById("tv-search-bar");
    if (searchToggle && searchBar) {
      searchToggle.addEventListener("click", () => {
        searchBar.hidden = !searchBar.hidden;
        if (!searchBar.hidden) searchBar.querySelector("input")?.focus();
      });
    }

    // Mobile Menu
    document.getElementById("tv-menu-open")?.addEventListener("click", () => setMenuOpen(true));
    document.getElementById("tv-menu-close")?.addEventListener("click", () => setMenuOpen(false));
    menuBackdrop?.addEventListener("click", () => setMenuOpen(false));

    // Cart Drawer
    document.getElementById("tv-cart-open")?.addEventListener("click", () => openCartDrawer("cart"));
    document.getElementById("tv-cart-close")?.addEventListener("click", closeCartDrawer);
    cartBackdrop?.addEventListener("click", closeCartDrawer);
    document.getElementById("tv-proceed-checkout")?.addEventListener("click", () => showDrawerStep("checkout"));
    document.getElementById("tv-back-to-cart")?.addEventListener("click", () => showDrawerStep("cart"));

    // Cart Item Qty / Remove Delegation
    document.getElementById("tv-cart-items")?.addEventListener("click", (e) => {
      const dec = e.target.closest("[data-cart-dec]");
      const inc = e.target.closest("[data-cart-inc]");
      const del = e.target.closest("[data-cart-del]");
      if (dec) updateQty(parseInt(dec.dataset.cartDec, 10), -1);
      else if (inc) updateQty(parseInt(inc.dataset.cartInc, 10), 1);
      else if (del) removeItem(parseInt(del.dataset.cartDel, 10));
    });

    // Global Add-to-Cart & Buy-Now Button Delegation (works on Home, Shop, Product Detail)
    document.addEventListener("click", (e) => {
      const addBtn = e.target.closest("[data-add-cart]");
      if (addBtn) {
        e.preventDefault();
        const qtyInputId = addBtn.dataset.qtyTarget;
        const qty = qtyInputId ? parseInt(document.getElementById(qtyInputId)?.value || "1", 10) : 1;
        addItem(
          {
            id: addBtn.dataset.id,
            name: addBtn.dataset.name,
            price: addBtn.dataset.price,
            image: addBtn.dataset.image,
            slug: addBtn.dataset.slug,
            stock: addBtn.dataset.stock,
          },
          qty,
          addBtn.dataset.openCart === "true"
        );
        return;
      }

      const buyBtn = e.target.closest("[data-buy-now]");
      if (buyBtn) {
        e.preventDefault();
        const qtyInputId = buyBtn.dataset.qtyTarget;
        const qty = qtyInputId ? parseInt(document.getElementById(qtyInputId)?.value || "1", 10) : 1;
        addItem(
          {
            id: buyBtn.dataset.id,
            name: buyBtn.dataset.name,
            price: buyBtn.dataset.price,
            image: buyBtn.dataset.image,
            slug: buyBtn.dataset.slug,
            stock: buyBtn.dataset.stock,
          },
          qty,
          false
        );
        openCartDrawer("checkout");
      }
    });

    // Payment radio change + Copy UPI ID
    document.getElementById("tv-payment-options")?.addEventListener("change", syncPaymentUI);
    document.getElementById("tv-copy-upi")?.addEventListener("click", () => {
      if (!CFG.upiId) return;
      if (navigator.clipboard) {
        navigator.clipboard.writeText(CFG.upiId).then(() => showToast("UPI ID copied!"));
      } else {
        showToast("UPI ID: " + CFG.upiId);
      }
    });

    // Coupon & Checkout Submit
    document.getElementById("co-coupon-apply")?.addEventListener("click", applyCoupon);
    document.getElementById("tv-checkout-form")?.addEventListener("submit", submitCheckout);

    // Flash messages: 2.8s mein auto-hide (errors ke liye 5s) + manual close
    const flashStack = document.getElementById("tv-flash-stack");
    if (flashStack) {
      const dismissFlash = (flashEl) => {
        if (!flashEl || flashEl.dataset.closing === "1") return;
        flashEl.dataset.closing = "1";
        flashEl.style.transition = "opacity 0.3s ease, transform 0.3s ease";
        flashEl.style.opacity = "0";
        flashEl.style.transform = "translateY(-6px)";
        setTimeout(() => {
          flashEl.remove();
          if (!flashStack.querySelector(".tv-flash")) {
            flashStack.remove();
          }
        }, 300);
      };

      flashStack.querySelectorAll(".tv-flash").forEach((flashEl) => {
        flashEl.querySelector(".tv-flash-close")?.addEventListener("click", () => {
          dismissFlash(flashEl);
        });

        const isError = flashEl.classList.contains("tv-flash-error");
        setTimeout(() => dismissFlash(flashEl), isError ? 5000 : 2800);
      });
    }
    // Escape key closes drawers
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        setMenuOpen(false);
        closeCartDrawer();
      }
    });

    // Auto-open checkout if returning right after login
    const params = new URLSearchParams(window.location.search);
    if (params.get("open_checkout") === "1" && cart.length > 0) {
      params.delete("open_checkout");
      const cleanUrl = window.location.pathname + (params.toString() ? "?" + params.toString() : "");
      window.history.replaceState({}, document.title, cleanUrl);
      openCartDrawer("checkout");
    }
  });

  window.TvamevCart = {
    add: addItem,
    open: openCartDrawer,
    close: closeCartDrawer,
    toast: showToast,
  };

// ==================================================
  // COMPACT FLIPKART-STYLE AUTH MODAL
  // ==================================================

  document.addEventListener("DOMContentLoaded", () => {
    const authModal = document.getElementById("tv-auth-modal");
    if (!authModal) return;

    const loginForm = document.getElementById("tv-modal-login-form");
    const regForm = document.getElementById("tv-modal-register-form");
    const heading = document.getElementById("tv-auth-modal-heading");
    const sub = document.getElementById("tv-auth-modal-sub");
    const tabs = authModal.querySelectorAll("[data-auth-tab]");

    function switchAuthTab(mode) {
      const isReg = mode === "register";
      if (loginForm) loginForm.hidden = isReg;
      if (regForm) regForm.hidden = !isReg;
      tabs.forEach((t) => t.classList.toggle("is-active", t.dataset.authTab === mode));
      if (heading) heading.textContent = isReg ? "Join Tvamev" : "Welcome Back";
      if (sub) {
        sub.textContent = isReg
          ? "Create your account for fast orders and saved delivery addresses."
          : "Access your orders, saved addresses, and faster checkout.";
      }
    }

    function openAuthModal(mode = "login", forCheckout = false) {
      setMenuOpen(false);
      closeCartDrawer();
      switchAuthTab(mode);

      const nextVal = forCheckout
        ? window.location.pathname + "?open_checkout=1"
        : window.location.pathname + window.location.search;

      ["tv-modal-login-next", "tv-modal-reg-next", "tv-modal-google-next"].forEach((id) => {
        const el = document.getElementById(id);
        if (el) el.value = nextVal;
      });

      authModal.hidden = false;
      authModal.setAttribute("aria-hidden", "false");
      body.style.overflow = "hidden";
    }

    function closeAuthModal() {
      authModal.hidden = true;
      authModal.setAttribute("aria-hidden", "true");
      body.style.overflow = "";
    }

    document.addEventListener("click", (e) => {
      const trigger = e.target.closest("[data-open-auth]");
      if (!trigger) return;
      e.preventDefault();
      openAuthModal(trigger.dataset.openAuth || "login", trigger.dataset.authCheckout === "1");
    });

    tabs.forEach((btn) => {
      btn.addEventListener("click", () => switchAuthTab(btn.dataset.authTab));
    });

    document.getElementById("tv-auth-close")?.addEventListener("click", closeAuthModal);
    authModal.addEventListener("click", (e) => {
      if (e.target === authModal) closeAuthModal();
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !authModal.hidden) closeAuthModal();
    });
  });

})();