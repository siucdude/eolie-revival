// Runs one user script (eolie/webview_user_scripts.py fills the @...@ in).
//
// A script that asks for anything special runs in a world of its own, where
// the page's code cannot reach. Only one that asks for nothing special runs
// next to that code (data.page_world). Whatever is given to it there, the page
// can take: never send it saved settings or anything else of the person's.
// Its channel to Eolie takes nothing but "running" and "error".
(function (text, run) {
    "use strict";
    const {parse, stringify} = JSON;
    const {keys, create} = Object;
    const {apply, defineProperty} = Reflect;
    const Object_has = Object.prototype.hasOwnProperty;
    // Not "object[key] = value": the key can be "__proto__"
    const define = (object, key, value) => defineProperty(object, key, {
        __proto__: null, value, writable: true, enumerable: true,
        configurable: true});
    const then = Promise.prototype.then;
    const resolved = Promise.resolve.bind(Promise);
    const data = parse(text);
    const later = window.setTimeout.bind(window);
    const log = console.log.bind(console);

    const top = window === window.top;
    if (data.noframes && !top)
        return;
    const address = location.href;
    // Eolie's own pages, and its warnings, which are about:blank here
    if (!/^(https?|file):/.test(address))
        return;
    const plain = address.split("#")[0];
    const fits = rules => rules.some(([rule, own]) => {
        try {
            return new RegExp(rule, "i").test(own ? address : plain);
        } catch (e) {
            return false;
        }
    });
    if (!fits(data.includes) || fits(data.excludes))
        return;

    const handler = window.webkit.messageHandlers[data.handler];
    const post = handler.postMessage.bind(handler);
    // Text by text: a page can give lists and objects a "toJSON" of its own,
    // and old libraries do. Plain text has none.
    const say = (what, ...parts) => {
        let message = "[" + stringify(what);
        for (let i = 0; i < parts.length; i++)
            message += "," + stringify(parts[i]);
        return post(message + "]");
    };

    // --- errors: the first one is told. One in a promise reaches the window
    // together with the page's own, and WebKit's name for this script, as in
    // "user-script:3", tells them apart. For a timer or a listener WebKit
    // says only "Script error.", so those cannot be told.
    let failed = false;
    const find = String.prototype.indexOf;
    const mine = (/user-script:\d+/.exec(new Error().stack) || [""])[0] + ":";
    const fail = error => {
        if (failed)
            return;
        failed = true;
        say("error", "" + error);
    };
    window.addEventListener("unhandledrejection", event => {
        const stack = event.reason?.stack;
        if (mine !== ":" && typeof stack === "string" &&
                apply(find, stack, [mine]) !== -1)
            fail(event.reason);
    });

    // --- saved settings: key -> JSON text
    const values = data.values;
    let revision = data.revision;
    const listeners = create(null);
    let listener_id = 0;
    const read = json => json === undefined || json === null ?
        undefined : parse(json);
    const tell = (key, old, now, remote) => {
        const ids = keys(listeners);
        for (let i = 0; i < ids.length; i++) {
            const listener = listeners[ids[i]];
            if (listener && listener.key === key)
                listener.call(key, read(old), read(now), remote);
        }
    };
    const has = key => apply(Object_has, values, [key]);
    const get = (key, fallback) => has(key) ? parse(values[key]) : fallback;
    // Changes of our own that Python has not read yet: older news of these
    // keys must not undo them
    const pending = create(null);
    // Resolves when Eolie has it. Too much to save: the old value is back
    const sent = (key, old, answer) => {
        pending[key] = (pending[key] || 0) + 1;
        return answer.then(said => {
            pending[key]--;
            if (said !== "refused" && said !== "off")
                return;
            if (!pending[key]) {
                if (old === undefined)
                    delete values[key];
                else
                    define(values, key, old);
            }
            const error = new Error(said === "off" ?
                "The script is switched off" :
                "There is no room to save " + key.slice(0, 80));
            fail(error);
            throw error;
        });
    };
    const set = (key, value) => {
        key = "" + key;
        const json = stringify(value);
        if (json === undefined)
            return remove(key);
        const old = has(key) ? values[key] : undefined;
        if (old === json)
            return resolved();
        define(values, key, json);
        const done = sent(key, old, say("set", key, json));
        tell(key, old, json, false);
        return done;
    };
    const remove = key => {
        key = "" + key;
        if (!has(key))
            return resolved();
        const old = values[key];
        delete values[key];
        const done = sent(key, old, say("delete", key));
        tell(key, old, undefined, false);
        return done;
    };
    // Python answers when another page saved something
    const watch = () => apply(then, say("watch", revision), [answer => {
        if (typeof answer !== "string" || !answer)
            return;
        const news = parse(answer);
        const changes = news[1];
        // All there is, for a page that missed too much
        if (news[2]) {
            const there = new Set(changes.map(change => change[0]));
            for (const key of keys(values)) {
                if (!there.has(key))
                    changes.push([key, null]);
            }
        }
        revision = news[0];
        for (let i = 0; i < changes.length; i++) {
            const key = changes[i][0];
            const json = changes[i][1];
            if (pending[key])
                continue;
            const old = has(key) ? values[key] : undefined;
            if (json === null)
                delete values[key];
            else
                define(values, key, json);
            if ((json === null ? undefined : json) !== old)
                tell(key, old, json, true);
        }
        watch();
    }]);

    // --- menu commands
    const commands = create(null);
    const page = "" + Math.random();
    const offer = id => apply(then, say("command",
        page + id, commands[id].name), [answer => {
        if (answer !== "run" || !commands[id])
            return;
        // Before the command: it can take the page away
        const {call} = commands[id];
        offer(id);
        call(new MouseEvent("click"));
    }]);
    let command_id = 0;

    const style = css => {
        const element = document.createElement("style");
        element.textContent = css;
        const parent = document.head || document.documentElement;
        if (parent)
            parent.appendChild(element);
        // A strict page refuses the element, but not this
        if (!element.sheet) {
            const sheet = new CSSStyleSheet();
            sheet.replaceSync(css);
            document.adoptedStyleSheets =
                [...document.adoptedStyleSheets, sheet];
        }
        return element;
    };

    const api = {
        GM_getValue: get,
        // The first error is told already
        GM_setValue: (key, value) => {
            set(key, value).catch(() => {});
        },
        GM_deleteValue: key => {
            remove(key).catch(() => {});
        },
        GM_listValues: () => keys(values),
        GM_addValueChangeListener: (key, call) => {
            listeners[++listener_id] = {key: "" + key, call};
            return listener_id;
        },
        GM_removeValueChangeListener: id => {
            delete listeners[id];
        },
        GM_addStyle: css => style("" + css),
        GM_addElement: (...args) => {
            const parent = typeof args[0] === "string" ?
                document.head || document.body || document.documentElement :
                args.shift();
            const element = document.createElement(args[0]);
            const attributes = args[1] || {};
            for (const name of keys(attributes)) {
                if (name === "textContent")
                    element.textContent = attributes[name];
                else
                    element.setAttribute(name, attributes[name]);
            }
            parent.appendChild(element);
            return element;
        },
        GM_openInTab: (url, options) => {
            const active = typeof options === "object" && options ?
                options.active !== false : options !== true;
            say("open", new URL(url, location.href).href, active);
            return {close() {}, closed: false, onclose: null};
        },
        GM_setClipboard: text => {
            say("clipboard", "" + text);
        },
        GM_log: (...args) => apply(log, undefined, args),
        GM_registerMenuCommand: (name, call) => {
            const id = ++command_id;
            commands[id] = {name: "" + name, call};
            offer(id);
            return id;
        },
        GM_unregisterMenuCommand: id => {
            if (commands[id]) {
                delete commands[id];
                say("uncommand", page + id);
            }
        },
        GM_notification: (text, title) => {
            if (typeof text === "object" && text)
                ({text, title} = text);
            say("notify", "" + (title || data.info.script.name),
                "" + (text || ""));
        },
        GM_getResourceText: name => data.resources[name]?.text,
        GM_getResourceURL: name => data.resources[name]?.url,
        GM_info: data.info,
        unsafeWindow: window,
    };
    const GM = {info: data.info};
    for (const name of data.grants) {
        const call = api[name];
        if (!name.startsWith("GM_") || typeof call !== "function")
            continue;
        const modern = name.slice(3);
        const waits = {setValue: set, deleteValue: remove}[modern] || call;
        GM[modern] = (...args) => resolved(apply(waits, undefined, args));
        if (modern === "getResourceURL")
            GM.getResourceUrl = GM[modern];
    }
    if (!data.page_world) {
        // Its own window object: the page keeps the real functions
        if (data.grants.includes("window.close"))
            window.close = () => say("close");
        if (data.grants.includes("window.focus"))
            window.focus = () => say("focus");
    }

    const watching = data.watch;
    const url_changes = data.grants.includes("window.onurlchange");
    const given = data.names.map(name => name === "GM" ? GM : api[name]);
    const start = () => {
        if (url_changes) {
            let last = location.href;
            window.onurlchange = null;
            window.setInterval(() => {
                if (location.href === last)
                    return;
                last = location.href;
                const event = new Event("urlchange");
                event.url = last;
                window.dispatchEvent(event);
                if (typeof window.onurlchange === "function")
                    window.onurlchange(event);
            }, 500);
        }
        try {
            apply(apply(run, window, given), window, []);
        } catch (e) {
            fail(e);
            throw e;
        }
    };
    say("running");
    if (watching)
        watch();
    window.addEventListener("pageshow", event => {
        // Back to a page that was kept: Python forgot what it had asked
        if (!event.isTrusted || !event.persisted)
            return;
        say("running");
        if (watching)
            watch();
        const ids = keys(commands);
        for (let i = 0; i < ids.length; i++)
            offer(ids[i]);
    });

    const loading = document.readyState === "loading";
    if (data.run_at === "document-start" || (!loading &&
                                             data.run_at !== "document-idle")) {
        start();
    } else if (data.run_at === "document-body") {
        if (document.body) {
            start();
        } else {
            const observer = new MutationObserver(() => {
                if (document.body) {
                    observer.disconnect();
                    start();
                }
            });
            observer.observe(document, {childList: true, subtree: true});
        }
    } else {
        const idle = data.run_at !== "document-end";
        const ready = () => idle ? later(start, 0) : start();
        if (loading)
            document.addEventListener("DOMContentLoaded", ready, {once: true});
        else
            ready();
    }
})(@DATA@, function (@NAMES@) {
return function () {
@CODE@
};
});
