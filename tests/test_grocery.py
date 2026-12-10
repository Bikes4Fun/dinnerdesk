from fractions import Fraction

from app.domain.grocery import (
    IngredientQuantities,
    IngredientQuantityTypes,
    coerce_qty_name,
    grocery_item_name,
    grocery_names,
    merge_grocery,
)
from app.domain.ingredients import aisle_for, zone_for


def test_black_pepper_is_not_produce():
    assert aisle_for("black pepper") == "pantry"
    assert aisle_for("white pepper") == "pantry"
    assert aisle_for("cayenne pepper") == "pantry"
    assert aisle_for("bell pepper") == "produce"
    assert aisle_for("jalapeño peppers") == "produce"


def test_aisles_put_shelf_forms_in_pantry_and_fresh_herbs_in_produce():
    for name in ["garlic powder", "onion powder", "red pepper flakes", "dried thyme", "tomato paste",
                 "cornstarch", "apple cider vinegar", "fish sauce", "peanut butter", "coconut milk",
                 "corn tortillas", "chicken broth", "canned diced tomatoes", "avocado oil"]:
        assert aisle_for(name) == "pantry", name
    for name in ["fresh thyme", "chives", "shallot", "leeks", "arugula", "blueberries", "eggplants",
                 "butternut squash", "butter lettuce", "green beans", "sugar snap peas", "garlic"]:
        assert aisle_for(name) == "produce", name
    assert aisle_for("shredded mozzarella") == "dairy"
    assert aisle_for("half and half") == "dairy"
    assert aisle_for("sea scallops") == "meat"


def test_deli_frozen_and_unknown_aisle_defaults():
    for name in ["hummus", "guacamole", "extra firm tofu", "tzatziki sauce", "deli roast beef",
                 "sliced turkey breast", "rotisserie chicken", "prosciutto"]:
        assert aisle_for(name) == "deli", name
    for name in ["frozen peas", "frozen, riced cauliflower", "frozen cherries", "pre-cooked vegan sausage",
                 "veggie burger patties, plant-based", "veggie ground, plant based", "meatless meatballs"]:
        assert aisle_for(name) == "frozen", name
    assert aisle_for("vegan chicken broth") == "pantry"
    assert aisle_for("paper towels") == "other"
    assert aisle_for("dish soap") == "other"


def test_merge_sums_same_ingredient_across_recipes():
    lines = merge_grocery(
        [
            {"name": "Onion", "quantity": "1", "recipe_id": 1, "recipe_name": "Tacos"},
            {"name": "onion", "quantity": "2", "recipe_id": 2, "recipe_name": "Chili"},
            {"name": "salt", "quantity": "", "recipe_id": 1, "recipe_name": "Tacos"},
        ],
        pantry_have=set(),
        never_shop={"salt"},
        aliases={"cilantro": "cilantro"},
    )
    by_name = {x["name"]: x for x in lines}
    assert by_name["yellow onion"]["quantity"] == "3"
    assert by_name["yellow onion"]["used_by"] == ["Tacos", "Chili"]
    assert by_name["yellow onion"]["used_in"] == [
        {"id": 1, "name": "Tacos", "quantity": "1"},
        {"id": 2, "name": "Chili", "quantity": "2"},
    ]
    assert by_name["salt"]["never_shop"] is True
    assert by_name["salt"]["checked"] is True


def test_merge_applies_alias_and_pantry_flag():
    lines = merge_grocery(
        [
            {
                "name": "coriander leaves",
                "quantity": "1 bunch",
                "recipe_id": 3,
                "recipe_name": "Pico",
            }
        ],
        pantry_have={"cilantro"},
        never_shop=set(),
        aliases={"coriander leaves": "cilantro"},
    )
    assert len(lines) == 1
    assert lines[0]["name"] == "cilantro"
    assert lines[0]["from_pantry"] is True
    assert lines[0]["checked"] is False
    assert lines[0]["aisle"] == "produce"


def test_merge_applies_override_and_collapses_lines():
    lines = merge_grocery(
        [
            {
                "name": "chicken thighs, bone-in skin-on",
                "quantity": "1 lb",
                "recipe_id": 1,
                "recipe_name": "Sheet pan",
            },
            {
                "name": "chicken thighs, boneless skinless",
                "quantity": "2 lb",
                "recipe_id": 2,
                "recipe_name": "Skillet",
            },
        ],
        pantry_have=set(),
        never_shop=set(),
        aliases={},
        overrides={
            "chicken thighs, bone-in skin-on": "chicken thighs, boneless skinless",
        },
    )
    assert len(lines) == 1
    assert lines[0]["name"] == "boneless skinless chicken thighs"
    assert lines[0]["quantity"] == "3 lb"
    assert [m["name"] for m in lines[0]["used_in"]] == ["Sheet pan", "Skillet"]
    assert [m["quantity"] for m in lines[0]["used_in"]] == ["1 lb", "2 lb"]


def test_merge_adds_duplicate_amounts():
    lines = merge_grocery(
        [
            {"name": "chicken breasts, boneless skinless", "quantity": "1 lb", "recipe_id": 1, "recipe_name": "Kebabs"},
            {"name": "chicken breasts, boneless skinless", "quantity": "1 lb", "recipe_id": 2, "recipe_name": "Broccoli"},
        ],
        pantry_have=set(),
        never_shop=set(),
        aliases={},
    )
    assert lines[0]["quantity"] == "2 lb"


def test_merge_sums_three_same_unit_and_keeps_meal_qty():
    lines = merge_grocery(
        [
            {"name": "chicken breast", "quantity": "1 lb", "recipe_id": 1, "recipe_name": "A"},
            {"name": "chicken breast", "quantity": "2 lb", "recipe_id": 2, "recipe_name": "B"},
            {"name": "chicken breast", "quantity": "3 lb", "recipe_id": 3, "recipe_name": "C"},
        ],
        pantry_have=set(),
        never_shop=set(),
        aliases={},
    )
    assert lines[0]["quantity"] == "6 lb"
    assert [m["quantity"] for m in lines[0]["used_in"]] == ["1 lb", "2 lb", "3 lb"]


def test_combine_mixed_units_stays_joined():
    from app.domain.grocery import combine_quantities

    assert combine_quantities(["1 bunch", "1 lb"]) == "1 bunch + 1 lb"
    assert combine_quantities(["½ cup", "1/2 cup"]) == "1 cup"
    assert combine_quantities(["1 lb", "2 lb", "3 lb"]) == "6 lb"
    assert combine_quantities(["1 pound", "2 pounds", "3 pounds"]) == "6 lb"
    assert combine_quantities(["1 pound + 2 pounds + 3 pounds"]) == "6 lb"
    assert combine_quantities(["1 (6 oz) pkg", "1 (6 oz) pkg"]) == "2 (6 oz) pkg"


def test_scale_quantity():
    from fractions import Fraction

    from app.domain.grocery import scale_quantity

    assert scale_quantity("1", Fraction(2, 1)) == "2"
    assert scale_quantity("1 cup", Fraction(1, 2)) == "1/2 cup"
    assert scale_quantity("⅔ cup", Fraction(3, 2)) == "1 cup"


def test_merge_collapses_lime_plurals():
    lines = merge_grocery(
        [
            {"name": "lime", "quantity": "1", "recipe_id": 1, "recipe_name": "Ranch"},
            {"name": "limes", "quantity": "2", "recipe_id": 2, "recipe_name": "Burrito"},
        ],
        pantry_have=set(),
        never_shop=set(),
        aliases={},
    )
    assert len(lines) == 1
    assert lines[0]["name"] == "lime"
    assert lines[0]["quantity"] == "3"


def test_merge_jalapeno_alias():
    lines = merge_grocery(
        [
            {"name": "jalapeño", "quantity": "1", "recipe_id": 1, "recipe_name": "A"},
            {"name": "jalapeño peppers", "quantity": "2", "recipe_id": 2, "recipe_name": "B"},
        ],
        pantry_have=set(),
        never_shop=set(),
        aliases={},
    )
    assert len(lines) == 1
    assert "jalape" in lines[0]["name"]
    assert lines[0]["quantity"] == "3"


def test_merge_collapses_all_purpose_flour_spellings():
    lines = merge_grocery(
        [
            {"name": "all purpose flour", "quantity": "1 cup", "recipe_id": 1, "recipe_name": "A"},
            {"name": "all-purpose flour", "quantity": "1 cup", "recipe_id": 2, "recipe_name": "B"},
        ],
        pantry_have=set(),
        never_shop=set(),
        aliases={},
    )
    assert len(lines) == 1
    assert lines[0]["name"] == "all-purpose flour"
    assert lines[0]["quantity"] == "2 cups"


def test_coerce_repairs_unit_stuck_in_name():
    from app.domain.grocery import coerce_qty_name, split_ingredient_line

    assert split_ingredient_line("1 cup plain Greek yogurt") == ("1 cup", "plain Greek yogurt")
    assert split_ingredient_line("½ cup olives") == ("1/2 cup", "olives")
    assert split_ingredient_line("⅔ cup plain greek yogurt") == ("2/3 cup", "plain greek yogurt")
    assert split_ingredient_line("1½ cups flour") == ("1 1/2 cups", "flour")
    assert split_ingredient_line("1 (4 oz) pkg crumbled feta cheese") == (
        "1 (4 oz) pkg",
        "crumbled feta cheese",
    )
    assert split_ingredient_line("2% milk") == ("", "2% milk")
    assert coerce_qty_name("1", "cup plain greek yogurt") == ("1 cup", "plain greek yogurt")
    assert coerce_qty_name("1", "lb chicken breasts, boneless skinless") == (
        "1 lb",
        "chicken breasts, boneless skinless",
    )
    assert coerce_qty_name("4", "oz feta cheese") == ("4 oz", "feta cheese")
    assert coerce_qty_name("1", "tsp powdered chicken broth") == (
        "1 tsp",
        "powdered chicken broth",
    )
    assert coerce_qty_name("1 lb", "chicken breasts, boneless skinless") == (
        "1 lb",
        "chicken breasts, boneless skinless",
    )
    assert coerce_qty_name("⅔", "cup plain greek yogurt") == ("2/3 cup", "plain greek yogurt")
    assert coerce_qty_name("", "⅔ cup plain greek yogurt") == ("2/3 cup", "plain greek yogurt")


def test_merge_repairs_kebab_style_overlay_and_merges_chicken():
    lines = merge_grocery(
        [
            {
                "name": "cup plain greek yogurt",
                "quantity": "1",
                "recipe_id": 2599,
                "recipe_name": "Chicken Kebabs",
            },
            {
                "name": "oz feta cheese",
                "quantity": "4",
                "recipe_id": 2599,
                "recipe_name": "Chicken Kebabs",
            },
            {
                "name": "lb chicken breasts, boneless skinless",
                "quantity": "1",
                "recipe_id": 2599,
                "recipe_name": "Chicken Kebabs",
            },
            {
                "name": "tsp powdered chicken broth",
                "quantity": "1",
                "recipe_id": 2599,
                "recipe_name": "Chicken Kebabs",
            },
            {
                "name": "boneless skinless chicken breasts",
                "quantity": "1 lb",
                "recipe_id": 12,
                "recipe_name": "Cheesy Cheddar Broccoli & Chicken",
            },
        ],
        pantry_have=set(),
        never_shop=set(),
        aliases={},
    )
    by_name = {x["name"]: x for x in lines}
    assert "cup plain greek yogurt" not in by_name
    assert by_name["plain greek yogurt"]["quantity"] == "1 cup"
    assert by_name["feta cheese"]["quantity"] == "4 oz"
    assert by_name["powdered chicken broth"]["aisle"] == "pantry"
    assert by_name["boneless skinless chicken breasts"]["aisle"] == "meat"
    assert by_name["boneless skinless chicken breasts"]["quantity"] == "2 lb"
    assert by_name["boneless skinless chicken breasts"]["used_by"] == [
        "Chicken Kebabs",
        "Cheesy Cheddar Broccoli & Chicken",
    ]


def test_merge_collapses_prep_notes_on_the_same_ingredient():
    """The reported case: two recipes using cilantro, written differently (#90)."""
    lines = merge_grocery(
        [
            {"name": "fresh cilantro, chopped", "quantity": "1/4 cup", "recipe_id": 1,
             "recipe_name": "Cilantro lime ranch"},
            {"name": "cilantro", "quantity": "1/4 cup", "recipe_id": 2,
             "recipe_name": "Cilantro burger"},
        ],
        pantry_have=set(),
        never_shop=set(),
        aliases={},
    )
    assert len(lines) == 1
    assert lines[0]["name"] == "cilantro"
    assert lines[0]["quantity"] == "1/2 cup"
    assert lines[0]["used_by"] == ["Cilantro lime ranch", "Cilantro burger"]


def test_prep_notes_do_not_swallow_part_of_the_name():
    for name in ["beans, black", "milk, 2%", "tomato, roma", "chicken, thighs"]:
        assert grocery_names(name) == [name], name


def test_leading_preparation_joins_the_same_line():
    lines = merge_grocery(
        [
            {"name": "cilantro", "quantity": "1/4 cup chopped", "recipe_id": 1,
             "recipe_name": "Cilantro lime ranch"},
            {"name": "cilantro", "quantity": "1/4 cup cilantro", "recipe_id": 2,
             "recipe_name": "Cilantro burger"},
            {"name": "fresh cilantro, chopped", "quantity": "2 tbsp", "recipe_id": 3,
             "recipe_name": "Tacos"},
        ],
        pantry_have=set(),
        never_shop=set(),
        aliases={},
    )
    assert len(lines) == 1
    assert lines[0]["name"] == "cilantro"
    assert lines[0]["quantity"] == "1/2 cup + 2 tbsp"
    assert len(lines[0]["used_in"]) == 3


def test_shelf_forms_are_not_treated_as_preparations():
    # Each of these names a different product from the plain food, so it keeps its own line.
    for name in ["crushed tomatoes", "diced tomatoes", "shredded mozzarella", "grated parmesan"]:
        assert grocery_item_name(name, {}, {}) == name, name


def test_quantity_that_repeats_the_food_does_not_double_the_name():
    qty, name = coerce_qty_name("1/4 cup cilantro", "cilantro")
    assert (qty, name) == ("1/4 cup", "cilantro")
    assert coerce_qty_name("2 onions", "onion") == ("2", "onions")


def test_prep_notes_and_parentheses_reduce_to_the_food():
    assert grocery_names("parsley, leaves only")[-1] == "parsley"
    assert grocery_names("onion (diced), chopped")[-1] == "onion"
    assert grocery_names("chicken, cooked and shredded")[-1] == "chicken"
    assert grocery_names("freshly grated parmesan")[-1] == "grated parmesan"


def test_pantry_item_matches_a_recipe_name_with_a_prep_note():
    lines = merge_grocery(
        [{"name": "spinach, chopped", "quantity": "2 cups", "recipe_id": 1, "recipe_name": "A"}],
        pantry_have={"spinach"},
        never_shop=set(),
        aliases={},
    )
    assert len(lines) == 1
    assert lines[0]["from_pantry"] is True


def test_catalog_name_keeps_its_own_identity():
    # "black pepper" is in the catalog, so nothing shortens it to "pepper".
    assert grocery_item_name("black pepper", {}, {}) == "black pepper"


def test_quantity_type_extraction_and_suggestion():
    assert issubclass(IngredientQuantityTypes, IngredientQuantities)
    assert IngredientQuantityTypes.measure_type("12 oz") == "oz"
    assert IngredientQuantityTypes.measure_type("4 (4 oz) fillets") == "count"
    assert IngredientQuantityTypes.measure_type("2") == "count"
    assert IngredientQuantityTypes.measure_type("1 small bunch") == "bunch"
    assert IngredientQuantityTypes.measure_type("1 small onion") == "count"
    assert IngredientQuantityTypes.measure_type("1 (14.5 oz) can") == "can"
    assert IngredientQuantityTypes.measure_type("8 fl. oz.") == "fl oz"
    assert IngredientQuantityTypes.measure_type("to taste") == ""

    assert IngredientQuantityTypes.normalize("Ounces") == "oz"
    assert IngredientQuantityTypes.normalize("# of items") == "count"
    assert IngredientQuantityTypes.normalize("cans") == "can"
    assert IngredientQuantityTypes.normalize("  Loaf ") == "loaf"

    assert IngredientQuantityTypes.suggest("salmon fillets", "fridge", ["12 oz", "16 oz", "2 fillets"]) == "oz"
    assert IngredientQuantityTypes.suggest("salmon fillets", "fridge", ["2 fillets", "4 (4 oz) fillets"]) == "count"
    assert IngredientQuantityTypes.suggest("canned black beans", "dry", []) == "can"
    assert IngredientQuantityTypes.suggest("ground cumin", "spices", ["to taste"]) == "tsp"


def test_parenthetical_notes_are_ignored():
    note = "(about 1 6oz fillet per person)"
    for qty, name in [
        (f"1 1/2 lb {note}", "salmon fillet"),
        ("1 1/2 lb", f"salmon fillet {note}"),
        ("", f"1 1/2 lb salmon fillet {note}"),
        ("", f"1 1/2 lb {note} salmon fillet"),
    ]:
        assert coerce_qty_name(qty, name) == ("1 1/2 lb", "salmon fillet"), (qty, name)
    assert coerce_qty_name("2", "salmon fillets (skin on), patted dry") == ("2", "salmon fillets, patted dry")
    assert coerce_qty_name("1 lb (16 oz)", "pasta") == ("1 lb", "pasta")
    assert IngredientQuantities.scale_quantity(f"1 1/2 lb {note}", Fraction(2)) == "3 lb"
    assert IngredientQuantities.combine_quantities([f"1 1/2 lb {note}", "1 ½ lb"]) == "3 lb"
    assert IngredientQuantityTypes.measure_type("1 1/2 lb (about 4 fillets)") == "lb"


def test_package_size_in_parentheses_is_kept():
    assert coerce_qty_name("", "1 (14 oz) can diced tomatoes") == ("1 (14 oz) can", "diced tomatoes")
    assert IngredientQuantities.combine_quantities(["1 (14 oz) can", "1 (28 oz) can"]) == "1 (14 oz) can + 1 (28 oz) can"


def test_noted_and_plain_lines_share_one_grocery_line():
    rows = [
        {"name": "salmon fillet (about 1 6oz fillet per person)", "quantity": "1 1/2 lb", "recipe_id": 1, "recipe_name": "A"},
        {"name": "salmon fillet", "quantity": "1 ½ lb", "recipe_id": 2, "recipe_name": "B"},
    ]
    lines = [line for line in merge_grocery(rows, set(), set(), {}) if "salmon" in line["name"]]
    assert len(lines) == 1 and lines[0]["quantity"] == "3 lb", lines


def test_without_notes_matches_the_shared_platform_fixture():
    import json
    from pathlib import Path

    from app.domain.grocery import without_notes

    fixture = json.loads((Path(__file__).parent / "fixtures" / "ingredient_notes.json").read_text())
    for case in fixture["cases"]:
        assert without_notes(case["quantity"]) == case["stripped"], case
