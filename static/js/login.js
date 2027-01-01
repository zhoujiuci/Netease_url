        (function () {
            var THEMES = ['netease-dark', 'light-fresh', 'vinyl-retro', 'aurora-blue'];
            var skinBar = document.getElementById('skin-bar');

            function applyTheme(theme) {
                if (THEMES.indexOf(theme) === -1) theme = 'netease-dark';
                document.documentElement.setAttribute('data-theme', theme);
                var btns = skinBar.querySelectorAll('.skin-btn');
                for (var i = 0; i < btns.length; i++) {
                    var on = btns[i].getAttribute('data-theme') === theme;
                    btns[i].classList.toggle('is-active', on);
                    btns[i].setAttribute('aria-pressed', on ? 'true' : 'false');
                }
                try { localStorage.setItem('netease_theme', theme); } catch (e) {}
            }
            skinBar.addEventListener('click', function (e) {
                var btn = e.target.closest('.skin-btn');
                if (btn) applyTheme(btn.getAttribute('data-theme'));
            });
            applyTheme(document.documentElement.getAttribute('data-theme') || 'netease-dark');

            function $(id) { return document.getElementById(id); }

            var loggedIn = false;
            var currentSlot = 'main';
            var SUB_SLOTS = ['sub1', 'sub2', 'sub3', 'sub4', 'sub5'];
            var SLOT_LABELS = { main: '主账号' };
            var SLOT_FILES = { main: 'cookie.txt' };
            for (var si = 1; si <= 5; si++) {
                SLOT_LABELS['sub' + si] = '子账号' + si;
                SLOT_FILES['sub' + si] = 'accounts/cookie_sub_' + si + '.txt';
            }
            var qrKey = null;
            var qrSlot = 'main';
            var qrPollTimer = null;
            var qrBusy = false;
            var qrLoaded = false;
            var qrLoading = false;
            var qrFetchId = 0;
            var qrForced = false;
            var accountStatus = null;
            var statusLoaded = false;
            var smsTimer = null;

            var qrImage = $('qr-image');
            var qrPlaceholder = $('qr-placeholder');
            var qrSuccess = $('qr-success');
            var qrStatus = $('qr-status');
            var qrMsg = $('qr-msg');
            var refreshBtn = $('refresh-btn');
            var qrValid = $('qr-valid');
            var qrLayout = $('qr-layout');
            var qrValidDesc = $('qr-valid-desc');
            var qrShowBtn = $('qr-show-btn');

            function slotLabel(slot) { return SLOT_LABELS[slot] || SLOT_LABELS.main; }
            function slotFile(slot) { return SLOT_FILES[slot] || SLOT_FILES.main; }
            function escHtml(v) {
                return String(v == null ? '' : v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
            }
            function neteaseVisibleSlots(accounts) {
                var visible = ['main'];
                for (var i = 0; i < SUB_SLOTS.length; i++) {
                    var s = SUB_SLOTS[i];
                    if ((accounts[s] && accounts[s].has_cookie) || s === currentSlot) visible.push(s);
                }
                return visible;
            }
            function setTargetSlot(slot) {
                currentSlot = SLOT_LABELS[slot] ? slot : 'main';
                qrForced = false;
                if (accountStatus) renderAccounts(accountStatus);
                if (!qrLayout.classList.contains('d-none')) {
                    qrLoaded = false;
                    loadQr();
                }
            }
            $('login-target').addEventListener('click', function (e) {
                var btn = e.target.closest('.target-btn');
                if (btn) setTargetSlot(btn.getAttribute('data-slot'));
            });
            $('netease-account-cards').addEventListener('click', function (e) {
                var clearBtn = e.target.closest('.account-clear');
                if (clearBtn) {
                    e.stopPropagation();
                    handleNeteaseClear(clearBtn.getAttribute('data-slot'));
                    return;
                }
                var addBtn = e.target.closest('#netease-add-sub-btn');
                if (addBtn) {
                    var accounts = (accountStatus && accountStatus.accounts) || {};
                    for (var i = 0; i < SUB_SLOTS.length; i++) {
                        var s = SUB_SLOTS[i];
                        if (!(accounts[s] && accounts[s].has_cookie) && s !== currentSlot) {
                            setTargetSlot(s);
                            break;
                        }
                    }
                    return;
                }
                var card = e.target.closest('.account-card');
                if (card) setTargetSlot(card.getAttribute('data-slot'));
            });
            $('netease-account-cards').addEventListener('keydown', function (e) {
                if (e.key !== 'Enter' && e.key !== ' ') return;
                if (e.target.closest('button')) return;
                var card = e.target.closest('.account-card');
                if (card) {
                    e.preventDefault();
                    setTargetSlot(card.getAttribute('data-slot'));
                }
            });
            function handleNeteaseClear(slot) {
                var label = slotLabel(slot);
                if (!confirm('确定要清除' + label + '的登录 Cookie 吗？')) return;
                postJson('/api/login/logout', { slot: slot }).then(function (res) {
                    if (res.ok && res.data && res.data.success) {
                        if (currentSlot === slot) currentSlot = 'main';
                        setMsg(qrMsg, '', '');
                        setMsg(phoneMsg, '', '');
                        loadStatus(false);
                    } else {
                        var tip = $('account-tip');
                        tip.textContent = (res.data && res.data.message) ? res.data.message : '清除登录失败';
                        tip.classList.add('is-warn');
                    }
                }).catch(function () {
                    var tip = $('account-tip');
                    tip.textContent = '网络异常，请确认服务已启动';
                    tip.classList.add('is-warn');
                });
            }

            function setMsg(el, text, type) {
                el.textContent = text || '';
                el.className = 'panel-msg' + (type ? ' is-' + type : '');
            }
            // 按钮忙碌态：追加同心双环 spinner 与进行中文案，结束后还原原始 HTML
            function setBtnBusy(btn, busy, busyText) {
                if (!btn) return;
                if (busy) {
                    if (!btn.dataset.idleHtml) btn.dataset.idleHtml = btn.innerHTML;
                    btn.disabled = true;
                    btn.setAttribute('aria-busy', 'true');
                    btn.innerHTML = '<span class="btn-spinner" aria-hidden="true"></span><span>' + escHtml(busyText || '处理中…') + '</span>';
                } else {
                    btn.disabled = false;
                    btn.removeAttribute('aria-busy');
                    if (btn.dataset.idleHtml) {
                        btn.innerHTML = btn.dataset.idleHtml;
                        delete btn.dataset.idleHtml;
                    }
                }
            }
            function setQrStatus(text, cls) {
                qrStatus.textContent = text;
                qrStatus.className = 'qr-status' + (cls ? ' ' + cls : '');
            }
            function renderAccounts(data) {
                var accounts = (data && data.accounts) || {};
                var visible = neteaseVisibleSlots(accounts);
                if (visible.indexOf(currentSlot) === -1) currentSlot = 'main';
                var cardsHtml = '';
                for (var i = 0; i < visible.length; i++) {
                    var slot = visible[i];
                    var a = accounts[slot] || {};
                    var hasCookie = !!a.has_cookie;
                    var dotClass = 'status-dot' + (a.logged_in ? ' is-online' : '');
                    var badgeText = '未登录';
                    var badgeClass = 'vip-badge';
                    var nickText = '未登录';
                    if (hasCookie && a.account_valid === false) {
                        badgeText = 'Cookie 已失效';
                        badgeClass += ' is-error';
                        nickText = '请重新登录';
                    } else if (hasCookie) {
                        var nameText = a.nickname || ('已登录' + (a.userId ? '（ID: ' + a.userId + '）' : ''));
                        if (a.is_vip === true) {
                            badgeText = 'VIP';
                            badgeClass += ' is-vip';
                        } else if (a.is_vip === false) {
                            badgeText = '无 VIP';
                            badgeClass += ' is-normal';
                        } else {
                            badgeText = '状态未知';
                        }
                        nickText = nameText;
                    }
                    var expireHtml = '';
                    var expireText = a.vip_expire_text || '';
                    if (hasCookie && a.account_valid !== false) {
                        if (expireText) {
                            var expCls = 'vip-expire is-show';
                            if (a.vip_expire_status === 'active') expCls += ' is-active';
                            else if (a.vip_expire_status === 'expired') expCls += ' is-expired';
                            expireHtml = '<div class="' + expCls + '">' + escHtml(expireText) + '</div>';
                        } else if (a.is_vip === true) {
                            expireHtml = '<div class="vip-expire is-show">VIP 到期时间暂未获取</div>';
                        }
                    }
                    var metaHtml = '<span class="meta-file" title="' + escHtml(a.cookie_file || slotFile(slot)) + '">' + escHtml(a.cookie_file || slotFile(slot)) + '</span>';
                    if (a.updated_at) metaHtml += '<span class="meta-time">更新：' + escHtml(a.updated_at) + '</span>';
                    var effHtml = (a.effective && data && data.logged_in) ? '<span class="effective-tag">生效中</span>' : '';
                    cardsHtml += '<div class="account-card' + (slot === currentSlot ? ' is-target' : '') + '" role="button" tabindex="0" aria-pressed="' + (slot === currentSlot ? 'true' : 'false') + '" data-slot="' + slot + '" title="点击设为本次登录保存的账号">' +
                        '<div class="account-head"><span class="account-name"><span class="' + dotClass + '"></span>' + slotLabel(slot) + effHtml + '</span>' +
                        '<span class="' + badgeClass + '">' + escHtml(badgeText) + '</span></div>' +
                        '<div class="account-nick">' + escHtml(nickText) + '</div>' + expireHtml +
                        '<div class="account-foot"><span class="account-meta">' + metaHtml + '</span>' +
                        (hasCookie ? '<button type="button" class="link-btn account-clear" data-slot="' + slot + '">清除</button>' : '') +
                        '</div></div>';
                }
                var subCount = 0;
                for (var k = 0; k < SUB_SLOTS.length; k++) {
                    if (accounts[SUB_SLOTS[k]] && accounts[SUB_SLOTS[k]].has_cookie) subCount++;
                }
                if (subCount < 5) {
                    cardsHtml += '<button type="button" class="account-add-btn" id="netease-add-sub-btn" style="grid-column:1/-1;">+ 添加子账号（' + subCount + '/5）</button>';
                }
                $('netease-account-cards').innerHTML = cardsHtml;

                var targetHtml = '<span>本次登录保存到：</span>';
                for (var t = 0; t < visible.length; t++) {
                    var vs = visible[t];
                    var va = accounts[vs] || {};
                    targetHtml += '<button type="button" class="target-btn' + (vs === currentSlot ? ' is-active' : '') + '" aria-pressed="' + (vs === currentSlot ? 'true' : 'false') + '" data-slot="' + vs + '">' +
                        slotLabel(vs) + ((va.has_cookie || vs === 'main') ? '' : '（新）') + '</button>';
                }
                $('login-target').innerHTML = targetHtml;

                var tip = $('account-tip');
                tip.className = 'account-tip';
                if (!data || !data.logged_in) {
                    tip.textContent = '主账号没有 VIP 时会自动切换到有 VIP 的子账号（最多 5 个子账号）';
                } else if (data.active_reason === 'both_no_vip') {
                    tip.textContent = '当前已登录账号都没有 VIP，高音质可能无法解析或下载（当前使用' + (data.active_label || '主账号') + '）';
                    tip.classList.add('is-warn');
                } else if (data.active_reason === 'sub_vip_fallback') {
                    tip.textContent = '当前生效：' + data.active_label + '（主账号无 VIP，已自动切换到有 VIP 的子账号）';
                    tip.classList.add('is-ok');
                } else if (data.active_label) {
                    tip.textContent = '当前生效：' + data.active_label + (data.any_vip ? '（VIP）' : '（未检测到 VIP）');
                    if (data.any_vip) tip.classList.add('is-ok');
                }
            }
            function hasValidAccount() {
                return !!(accountStatus && accountStatus.logged_in);
            }
            function renderQrValidPrompt() {
                var activeSlot = accountStatus && accountStatus.active_slot;
                var acct = (accountStatus && accountStatus.accounts && accountStatus.accounts[activeSlot]) || {};
                var parts = [];
                if (activeSlot) parts.push(slotLabel(activeSlot));
                if (acct.nickname) parts.push(acct.nickname);
                if (acct.vip_expire_text) parts.push(acct.vip_expire_text);
                else if (acct.is_vip === true) parts.push('VIP');
                else if (acct.is_vip === false) parts.push('无 VIP');
                qrValidDesc.textContent = '当前生效：' + (parts.join(' · ') || '账号有效');
            }
            function updateQrArea() {
                if (!statusLoaded) return;
                var showValid = hasValidAccount() && !qrForced;
                if (showValid) {
                    stopQrPolling();
                    qrLoaded = false;
                    renderQrValidPrompt();
                    qrLayout.classList.add('d-none');
                    qrValid.classList.remove('d-none');
                    return;
                }
                qrValid.classList.add('d-none');
                qrLayout.classList.remove('d-none');
                var qrPanelVisible = !$('panel-qr').classList.contains('d-none');
                if (qrPanelVisible && !qrLoading && !qrKey && !qrPollTimer && !qrLoaded) {
                    loadQr();
                }
            }
            function postJson(url, body) {
                return fetch(url, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(body || {})
                }).then(function (r) {
                    return r.json().catch(function () { return null; }).then(function (data) {
                        return { ok: r.ok, status: r.status, data: data };
                    });
                });
            }

            // ---------- 方式切换 ----------
            var tabs = document.querySelectorAll('#method-tabs .method-tab');
            var panels = document.querySelectorAll('.method-panel');
            function switchPanel(name) {
                for (var i = 0; i < tabs.length; i++) {
                    var on = tabs[i].getAttribute('data-panel') === name;
                    tabs[i].classList.toggle('is-active', on);
                    tabs[i].setAttribute('aria-selected', on ? 'true' : 'false');
                }
                for (var j = 0; j < panels.length; j++) {
                    panels[j].classList.toggle('d-none', panels[j].id !== 'panel-' + name);
                }
                if (name === 'qr') {
                    updateQrArea();
                }
            }
            for (var t = 0; t < tabs.length; t++) {
                tabs[t].addEventListener('click', function () {
                    switchPanel(this.getAttribute('data-panel'));
                });
            }

            // ---------- 状态 ----------
            function loadStatus(onFirstLoad) {
                var url = '/api/accounts/status' + (onFirstLoad ? '?refresh=1' : '');
                return fetch(url).then(function (r) { return r.json(); }).then(function (res) {
                    var data = (res && res.success && res.data) ? res.data : {};
                    loggedIn = !!data.logged_in;
                    accountStatus = data;
                    statusLoaded = true;
                    renderAccounts(data);
                    updateQrArea();
                    return data;
                }).catch(function () {
                    loggedIn = false;
                    accountStatus = { accounts: {}, logged_in: false };
                    statusLoaded = true;
                    renderAccounts(accountStatus);
                    updateQrArea();
                    if (onFirstLoad) $('account-tip').textContent = '无法连接服务，请确认服务已启动';
                    return {};
                });
            }

            // ---------- Cookie 导入 ----------
            var cookieBtn = $('cookie-import-btn');
            cookieBtn.addEventListener('click', function () {
                var input = $('cookie-input');
                var raw = input.value.trim();
                var msg = $('cookie-msg');
                if (!raw) {
                    setMsg(msg, '请先粘贴 Cookie 内容', 'error');
                    input.focus();
                    return;
                }
                setBtnBusy(cookieBtn, true, '验证并导入中...');
                setMsg(msg, '', '');
                postJson('/api/login/cookie', {
                    cookie: raw,
                    mode: $('cookie-mode').value,
                    slot: currentSlot
                }).then(function (res) {
                    if (res.ok && res.data && res.data.success) {
                        input.value = '';
                        setMsg(msg, 'Cookie 导入成功，已保存到' + slotLabel(currentSlot) + '（' + slotFile(currentSlot) + '）', 'success');
                        loadStatus(false);
                    } else {
                        var message = (res.data && res.data.message) ? res.data.message : 'Cookie 导入失败';
                        setMsg(msg, message, 'error');
                    }
                }).catch(function () {
                    setMsg(msg, '网络异常，请确认服务已启动', 'error');
                }).finally(function () {
                    setBtnBusy(cookieBtn, false);
                });
            });

            // ---------- 二维码扫码 ----------
            function stopQrPolling() {
                if (qrPollTimer) {
                    clearInterval(qrPollTimer);
                    qrPollTimer = null;
                }
                qrKey = null;
                qrBusy = false;
                qrLoading = false;
                qrFetchId += 1;
            }
            function resetQrView() {
                stopQrPolling();
                qrSuccess.classList.add('d-none');
                qrImage.classList.add('d-none');
                qrImage.removeAttribute('src');
                qrPlaceholder.classList.remove('d-none');
                qrPlaceholder.innerHTML = '<div class="spinner"></div>正在获取二维码...';
                setMsg(qrMsg, '', '');
                setQrStatus('正在生成二维码...', '');
            }
            function showQrPlaceholder(text) {
                qrSuccess.classList.add('d-none');
                qrImage.classList.add('d-none');
                qrPlaceholder.classList.remove('d-none');
                qrPlaceholder.innerHTML = text;
            }
            function loadQr() {
                resetQrView();
                qrSlot = currentSlot;
                qrLoaded = false;
                qrLoading = true;
                var requestId = ++qrFetchId;
                fetch('/api/login/qr', { method: 'POST' }).then(function (r) {
                    return r.json().then(function (data) { return { ok: r.ok, data: data }; });
                }).then(function (res) {
                    if (requestId !== qrFetchId) return;
                    qrLoading = false;
                    if (!res.ok || !res.data || !res.data.success) {
                        var message = (res.data && res.data.message) ? res.data.message : '获取二维码失败';
                        showQrPlaceholder('二维码获取失败');
                        setQrStatus('获取二维码失败', 'is-error');
                        setMsg(qrMsg, message, 'error');
                        return;
                    }
                    qrKey = res.data.data.key;
                    qrLoaded = true;
                    qrPlaceholder.classList.add('d-none');
                    qrImage.src = res.data.data.qr_image;
                    qrImage.classList.remove('d-none');
                    setQrStatus('请使用网易云音乐 App 扫描二维码（登录到' + slotLabel(qrSlot) + '）', '');
                    setMsg(qrMsg, '', '');
                    qrPollTimer = setInterval(checkQrStatus, 1500);
                }).catch(function () {
                    if (requestId !== qrFetchId) return;
                    qrLoading = false;
                    showQrPlaceholder('网络异常，无法获取二维码');
                    setQrStatus('网络异常', 'is-error');
                    setMsg(qrMsg, '无法连接服务，请确认服务已启动', 'error');
                });
            }
            function checkQrStatus() {
                if (!qrKey || qrBusy) return;
                qrBusy = true;
                var key = qrKey;
                var slot = qrSlot;
                fetch('/api/login/qr/status?key=' + encodeURIComponent(key) + '&slot=' + encodeURIComponent(slot)).then(function (r) {
                    return r.json().then(function (data) { return { ok: r.ok, data: data }; });
                }).then(function (res) {
                    qrBusy = false;
                    if (key !== qrKey) return;
                    if (!res.ok || !res.data || !res.data.success) {
                        var message = (res.data && res.data.message) ? res.data.message : '检查扫码状态失败';
                        setMsg(qrMsg, message, 'error');
                        return;
                    }
                    var data = res.data.data || {};
                    if (data.status === 'waiting') {
                        setQrStatus('请使用网易云音乐 App 扫描二维码（登录到' + slotLabel(slot) + '）', '');
                        setMsg(qrMsg, '', '');
                    } else if (data.status === 'scanned') {
                        setQrStatus('已扫码，请在手机上确认登录', 'is-scanned');
                        setMsg(qrMsg, '', '');
                    } else if (data.status === 'expired') {
                        stopQrPolling();
                        qrLoaded = false;
                        showQrPlaceholder('二维码已过期');
                        setQrStatus('二维码已过期，请点击刷新二维码', 'is-error');
                    } else if (data.status === 'success') {
                        stopQrPolling();
                        qrForced = false;
                        qrLoaded = true;
                        qrSuccess.classList.remove('d-none');
                        setQrStatus('登录成功，' + slotLabel(slot) + ' Cookie 已写入 ' + slotFile(slot), 'is-success');
                        setMsg(qrMsg, '登录成功，可以直接返回主页使用', 'success');
                        loadStatus(false);
                    } else if (data.status === 'error') {
                        stopQrPolling();
                        qrLoaded = false;
                        setQrStatus('登录失败，请刷新二维码重试', 'is-error');
                        setMsg(qrMsg, '登录返回异常状态码：' + (data.code !== undefined ? data.code : '未知'), 'error');
                    }
                }).catch(function () {
                    qrBusy = false;
                });
            }
            refreshBtn.addEventListener('click', loadQr);
            qrShowBtn.addEventListener('click', function () {
                qrForced = true;
                updateQrArea();
            });

            // ---------- 手机验证码登录 ----------
            var phoneInput = $('phone-input');
            var captchaInput = $('captcha-input');
            var countrySelect = $('country-code');
            var sendCodeBtn = $('send-code-btn');
            var phoneLoginBtn = $('phone-login-btn');
            var phoneMsg = $('phone-msg');

            function startSmsCooldown(seconds) {
                if (smsTimer) clearInterval(smsTimer);
                setBtnBusy(sendCodeBtn, false);
                var left = seconds;
                sendCodeBtn.disabled = true;
                sendCodeBtn.textContent = left + 's 后重试';
                smsTimer = setInterval(function () {
                    left -= 1;
                    if (left <= 0) {
                        clearInterval(smsTimer);
                        smsTimer = null;
                        sendCodeBtn.disabled = false;
                        sendCodeBtn.textContent = '发送验证码';
                    } else {
                        sendCodeBtn.textContent = left + 's 后重试';
                    }
                }, 1000);
            }

            sendCodeBtn.addEventListener('click', function () {
                var phone = phoneInput.value.replace(/\D/g, '');
                var countrycode = countrySelect.value;
                if (!/^\d{6,15}$/.test(phone)) {
                    setMsg(phoneMsg, '请输入正确的手机号', 'error');
                    phoneInput.focus();
                    return;
                }
                setBtnBusy(sendCodeBtn, true, '发送中...');
                setMsg(phoneMsg, '', '');
                postJson('/api/login/captcha/sent', {
                    phone: phone,
                    countrycode: countrycode
                }).then(function (res) {
                    if (res.ok && res.data && res.data.success) {
                        var cooldown = (res.data.data && res.data.data.cooldown) || 60;
                        setMsg(phoneMsg, '验证码已发送，请查看手机短信', 'success');
                        startSmsCooldown(cooldown);
                    } else {
                        setBtnBusy(sendCodeBtn, false);
                        var message = (res.data && res.data.message) ? res.data.message : '发送验证码失败';
                        setMsg(phoneMsg, message, 'error');
                    }
                }).catch(function () {
                    setBtnBusy(sendCodeBtn, false);
                    setMsg(phoneMsg, '网络异常，请确认服务已启动', 'error');
                });
            });

            phoneLoginBtn.addEventListener('click', function () {
                var phone = phoneInput.value.replace(/\D/g, '');
                var countrycode = countrySelect.value;
                var captcha = captchaInput.value.replace(/\D/g, '');
                if (!/^\d{6,15}$/.test(phone)) {
                    setMsg(phoneMsg, '请输入正确的手机号', 'error');
                    phoneInput.focus();
                    return;
                }
                if (!/^\d{4,8}$/.test(captcha)) {
                    setMsg(phoneMsg, '请输入正确的短信验证码', 'error');
                    captchaInput.focus();
                    return;
                }
                setBtnBusy(phoneLoginBtn, true, '登录中...');
                setMsg(phoneMsg, '', '');
                postJson('/api/login/cellphone', {
                    phone: phone,
                    countrycode: countrycode,
                    captcha: captcha,
                    slot: currentSlot
                }).then(function (res) {
                    if (res.ok && res.data && res.data.success) {
                        var data = res.data.data || {};
                        var nickname = data.nickname ? '：' + data.nickname : '';
                        captchaInput.value = '';
                        setMsg(phoneMsg, '登录成功' + nickname + '，' + slotLabel(currentSlot) + ' Cookie 已写入 ' + slotFile(currentSlot), 'success');
                        loadStatus(false);
                    } else {
                        var message = (res.data && res.data.message) ? res.data.message : '登录失败';
                        setMsg(phoneMsg, message, 'error');
                    }
                }).catch(function () {
                    setMsg(phoneMsg, '网络异常，请确认服务已启动', 'error');
                }).finally(function () {
                    setBtnBusy(phoneLoginBtn, false);
                });
            });

            switchPanel('qr');
            loadStatus(true);
        })();

        // 渐进增强：支持 WebGL2 的现代浏览器用 Glass-HQ 渲染真实折射液态玻璃，否则继续使用 CSS 毛玻璃
        (function () {
            if (!('OffscreenCanvas' in window)) return;
            // 减少动态或减少透明度时不启用折射玻璃，交给 CSS 实色兜底
            if (window.matchMedia && (window.matchMedia('(prefers-reduced-motion: reduce)').matches || window.matchMedia('(prefers-reduced-transparency: reduce)').matches)) return;
            var testCanvas = document.createElement('canvas');
            if (!testCanvas.getContext || !testCanvas.getContext('webgl2')) return;
            if (typeof CSS === 'undefined' || !CSS.supports || !CSS.supports('color', 'light-dark(#fff, #000)')) return;
            var targets = document.querySelectorAll('.skin-bar, .back-link');
            if (!targets.length) return;
            import('/static/vendor/glass-hq/index.js').then(function (mod) {
                try {
                    targets.forEach(function (el) {
                        mod.glass(el, { radius: 'capsule', interactive: false });
                    });
                    window.__glassHqApi = mod;
                    document.documentElement.classList.add('glass-hq-ready');
                } catch (e) {
                    console.warn('Liquid Glass 初始化失败，继续使用 CSS 毛玻璃：', e);
                }
            }).catch(function (e) {
                console.warn('Liquid Glass 加载失败，继续使用 CSS 毛玻璃：', e);
            });
        })();
