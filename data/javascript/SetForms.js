// Eolie replaces the words in @ signs with JSON strings
(function() {
    // The keyring can answer when another site is open already
    if (location.origin !== @ORIGIN@) {
        return;
    }
    const user_key = @INPUT_NAME@;
    const password_key = @INPUT_PASSWORD@;

    function key(input) {
        return input.getAttribute("name") || input.id || "";
    }

    function fill(input, value) {
        input.value = value;
        // Pages that keep the value in a script only see these
        input.dispatchEvent(new Event("input", {bubbles: true}));
        input.dispatchEvent(new Event("change", {bubbles: true}));
    }

    const inputs = Array.from(document.querySelectorAll("input"));
    const password = inputs.find(function(input) {
        return input.type == "password" && key(input) == password_key;
    });
    if (password === undefined) {
        return;
    }
    const root = password.closest("form") || document;
    if (user_key != "") {
        const user = Array.from(root.querySelectorAll("input")).find(function(input) {
            return input.type != "password" && key(input) == user_key;
        });
        if (user !== undefined) {
            fill(user, @USERNAME@);
        }
    }
    fill(password, @PASSWORD@);
})();
