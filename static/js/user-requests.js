/**
 * /user-requests/: contact messages and startup inquiries for the site admin.
 * The server decides who is an admin (tracker/requests_admin.py). Everything here was typed by
 * visitors, so it is only ever inserted as text, never as HTML.
 */
(function () {
    'use strict';
    const $ = (id) => document.getElementById(id);
    let unread = 0;
    let totals = {};
    let generation = 0;

    function el(tag, className, text) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text != null) node.textContent = text;
        return node;
    }

    function show(message, { signin = false, retry = false, signout = false, content = false } = {}) {
        $('req-status').textContent = message;
        $('req-signin').hidden = !signin;
        $('req-retry').hidden = !retry;
        $('req-signout').hidden = !signout;
        $('req-content').hidden = !content;
        if (!content) { $('req-messages').replaceChildren(); $('req-inquiries').replaceChildren(); }
    }

    function showCounts() {
        show(`${unread} unread of ${totals.messages} contact messages, ${totals.inquiries} startup inquiries.`, { content: true });
    }

    async function api(url, options = {}) {
        const session = await window.SupabaseAuth.getSession();
        if (!session) return { status: 401, data: {} };
        const response = await fetch(url, { ...options, headers: { ...options.headers, Authorization: `Bearer ${session.access_token}` } });
        return { status: response.status, data: await response.json().catch(() => ({})) };
    }

    function card(title, item, details) {
        const box = el('article', 'req-card');
        box.append(el('h3', '', title),
            el('p', 'req-meta', [item.name, item.email, ...details, new Date(item.created_at).toLocaleString()].filter(Boolean).join(' · ')));
        return box;
    }

    function replyLink(item, subject) {
        const link = el('a', 'btn btn-sm btn-outline-primary', 'Reply by email');
        link.href = `mailto:${encodeURIComponent(item.email)}?subject=${encodeURIComponent('Re: ' + subject)}`;
        return link;
    }

    function messageCard(item) {
        const box = card(item.subject, item, []);
        const toggle = el('button', 'btn btn-sm btn-outline-secondary');
        toggle.type = 'button';
        const paint = () => {
            box.classList.toggle('unread', !item.is_read);
            toggle.textContent = item.is_read ? 'Mark as unread' : 'Mark as read';
        };
        toggle.addEventListener('click', async () => {
            toggle.disabled = true;
            const wanted = !item.is_read;
            const result = await api(`/api/user-requests/messages/${item.id}/read/`, {
                method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ is_read: wanted }),
            }).catch(() => ({ status: 0, data: {} }));
            toggle.disabled = false;
            if (result.status !== 200) {
                $('req-status').textContent = result.data.error || 'Could not update the message. Please try again.';
                return;
            }
            item.is_read = wanted;
            unread += wanted ? -1 : 1;
            paint();
            showCounts();
        });
        const actions = el('div', 'req-actions');
        actions.append(replyLink(item, item.subject), toggle);
        box.append(el('p', 'req-text', item.message), actions);
        paint();
        return box;
    }

    function inquiryCard(item) {
        const place = item.latitude != null && item.longitude != null
            ? `location ${item.latitude.toFixed(4)}, ${item.longitude.toFixed(4)}` : '';
        const box = card(item.business_type, item, [item.phone, `${item.crowd_intensity} crowd`, place]);
        const actions = el('div', 'req-actions');
        actions.append(replyLink(item, `${item.business_type} inquiry`));
        box.append(actions);
        return box;
    }

    function fill(target, items, total, build, empty) {
        target.replaceChildren(...items.map(build));
        if (!items.length) target.append(el('p', 'req-meta', empty));
        if (total > items.length) target.append(el('p', 'req-meta', `Showing the newest ${items.length} of ${total}.`));
    }

    async function load() {
        const mine = ++generation;
        show('Checking your access…');
        const { status, data } = await api('/api/user-requests/').catch(() => ({ status: 0, data: {} }));
        if (mine !== generation) return;   // the account changed while this was loading
        const user = window.SupabaseAuth.getUser();
        try {
            if (status === 200 && user) localStorage.setItem('bi_admin_user', user.id);
            else if (status === 401 || status === 403) localStorage.removeItem('bi_admin_user');
        } catch (_e) { /* storage blocked */ }
        if (status === 401) return show('Sign in with the admin account to see user requests.', { signin: true });
        if (status === 403) return show(data.error || 'This account does not have admin access.', { signout: true });
        if (status !== 200) return show(data.error || 'Could not load the requests. Please try again.', { retry: true });
        unread = data.unread;
        totals = { messages: data.message_total, inquiries: data.inquiry_total };
        fill($('req-messages'), data.messages, data.message_total, messageCard, 'No contact messages yet.');
        fill($('req-inquiries'), data.inquiries, data.inquiry_total, inquiryCard, 'No startup inquiries yet.');
        return showCounts();
    }

    function start() {
        if (!$('user-requests')) return;
        $('req-retry').addEventListener('click', load);
        $('req-signout').addEventListener('click', (e) => window.SupabaseAuth.signOut(e));
        let userId;
        window.SupabaseAuth.ready.then((user) => {
            userId = user && user.id;
            window.SupabaseAuth.onChange((next) => {
                if ((next && next.id) !== userId) { userId = next && next.id; load(); }
            });
            load();
        });
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true });
    else start();
})();
