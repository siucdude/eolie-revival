// A click on a login field opens the menu of saved logins.
// Returns the names of the user name fields, one per line. The line after the
// last one is empty: that is also the name of a login with only a password.
(function() {
    const types = ["text", "email", "search", "tel"];
    const names = ["login", "user", "email"];
    let user_form_names = "";

    function key(input) {
        return input.getAttribute("name") || input.id || "";
    }

    function menu(input, name) {
        input.addEventListener("click", function() {
            window.webkit.messageHandlers.eolie.postMessage("@EOLIE_FORM_MENU_MESSAGE@\n" + name);
        });
    }

    document.querySelectorAll("form").forEach(function(form) {
        let password = null;
        let has_user = false;
        form.querySelectorAll("input").forEach(function(input) {
            const name = key(input);
            if (input.type == "password") {
                password = password || input;
            } else if (name != "" && (types.includes(input.type) ||
                    names.some(function(word) { return name.includes(word); }))) {
                has_user = true;
                user_form_names += name + "\n";
                menu(input, name);
            }
        });
        if (password !== null && !has_user) {
            menu(password, "");
        }
    });
    return user_form_names;
})();
