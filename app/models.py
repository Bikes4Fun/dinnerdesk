"""Shared Pydantic payloads."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator
from app.domain.report_options import ReportCatalog


class RecipeCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    servings: int = Field(default=4, ge=1, le=50)
    cooking_minutes: int | None = Field(default=None, ge=0, le=24 * 60)
    source_url: str = Field(default="", max_length=2000)
    ingredients: list[dict] = Field(default_factory=list)
    instructions: list[dict] = Field(default_factory=list)
    cookware: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    # Read off source_url by POST /recipes/import; the steps came from that site.
    imported: bool = False
    # The user's own photo (a data: URL), or else the imported page's photo to copy. The
    # page's photo link is kept either way as a fallback.
    photo_data: str | None = Field(default=None, max_length=7_000_000)
    photo_url: str = Field(default="", max_length=2000)


class RecipeImport(BaseModel):
    url: str = Field(min_length=1, max_length=2000)


class RecipePatch(BaseModel):
    photo_data: str | None = Field(default=None, max_length=7_000_000)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    servings: int | None = Field(default=None, ge=1, le=50)
    cooking_minutes: int | None = Field(default=None, ge=0, le=24 * 60)
    ingredients: list[dict] | None = None
    instructions: list[dict] | None = None
    cookware: list[str] | None = None
    tags: list[str] | None = None
    in_place: bool = True
    as_copy: bool = False


class RecipePhotoAdd(BaseModel):
    photo_data: str = Field(min_length=1, max_length=7_000_000)


class RecipeWorkflowPut(BaseModel):
    model_config = {"extra": "forbid"}
    to_edit: bool | None = None
    cook_priority: bool | None = None
    photos_good: bool | None = None
    photos_bad: bool | None = None
    delete_requested: bool | None = None
    dev_notes: str | None = Field(default=None, max_length=8000)


class RecipePhotoPrimary(BaseModel):
    path: str = Field(min_length=1, max_length=2000)


class RecipePhotoCreditPut(RecipePhotoPrimary):
    credit: str = Field(max_length=200)


class FavoritePut(BaseModel):
    on: bool


class RecipeAdminTogglePut(FavoritePut):
    dev_notes: str | None = Field(default=None, max_length=8000)


class RecipeVisibilityPut(RecipeAdminTogglePut):
    coming_soon: bool = False


class DevNotesPut(BaseModel):
    text: str = Field(default="", max_length=8000)


class IngredientReviewNotes(BaseModel):
    notes: str = Field(default="", max_length=8000)


class IngredientReviewAnswer(BaseModel):
    action: str = Field(pattern="^(standardize|alias|separate)$")
    target: str = Field(min_length=1, max_length=120)
    names: list[str] = Field(default_factory=list, max_length=100)


class IngredientReviewAudit(BaseModel):
    verdict: str = Field(pattern="^(looks_good|suggested_change|question)$")
    reason: str = Field(min_length=1, max_length=2000)
    suggested_action: str | None = Field(
        default=None,
        pattern="^(standardize|alias|separate)$",
    )
    suggested_target: str = Field(default="", max_length=120)
    suggested_names: list[str] = Field(default_factory=list, max_length=100)


class IngredientReviewAuditResolution(BaseModel):
    resolution: str = Field(
        pattern="^(confirmed|accepted_suggestion|revised|re_review)$"
    )


class HouseholdPut(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    prefs: dict | None = None


class GroceryStorePreference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)


class GroceryAislePreference(GroceryStorePreference):
    number: str = ""


class GroceryPreferencesPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    groupByStore: StrictBool | None = None
    showMeals: StrictBool | None = None
    hideChecked: StrictBool | None = None
    showAisleNums: StrictBool | None = None
    showEmoji: StrictBool | None = None
    stores: list[GroceryStorePreference] | None = None
    aisles: list[GroceryAislePreference] | None = None
    expected_revisions: dict[Literal["stores", "aisles"], str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_patch(self):
        changes = self.model_fields_set - {"expected_revisions"}
        if not changes or any(getattr(self, key) is None for key in changes):
            raise ValueError("Provide one or more non-null grocery preferences")
        lists = changes & {"stores", "aisles"}
        if lists != self.expected_revisions.keys():
            raise ValueError("Provide an expected revision for each list being changed")
        for key in lists:
            entries = getattr(self, key)
            if len({entry.id for entry in entries}) != len(entries):
                raise ValueError(f"Duplicate IDs in {key}")
        return self


class SlotIn(BaseModel):
    id: int | None = None
    recipe_id: int
    day_index: int | None = Field(default=None, ge=0, le=36500)
    meal_type: str = "dinner"
    servings: int | None = Field(default=None, ge=1, le=50)


class SlotsPut(BaseModel):
    slots: list[SlotIn]


class SlotPatch(BaseModel):
    cooked: bool | None = None
    servings: int | None = Field(default=None, ge=1, le=50)
    day_index: int | None = Field(default=None, ge=0, le=36500)
    scheduled_date: date | None = None
    unschedule: bool = False


class GroceryPatch(BaseModel):
    checked: bool | None = None
    quantity: str | None = Field(default=None, max_length=80)
    custom_text: str | None = Field(default=None, max_length=200)
    aisle: str | None = Field(default=None, max_length=40)
    store: str | None = Field(default=None, max_length=40)


class GroceryLineCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    quantity: str = Field(default="", max_length=80)
    store: str = Field(default="", max_length=40)
    aisle: str = Field(default="", max_length=40)


class PantryItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    have: bool = True
    never_shop: bool = False
    quantity: str = ""
    zone: str = "dry"


class PantryPut(BaseModel):
    items: list[PantryItemIn]


class PantryPatch(BaseModel):
    have: bool | None = None
    never_shop: bool | None = None
    quantity: str | None = Field(default=None, max_length=40)


class PantryItemUpsert(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    have: bool = True
    never_shop: bool = False
    quantity: str | None = Field(default=None, max_length=40)
    zone: str = "dry"


class OverrideIn(BaseModel):
    from_name: str = Field(min_length=1, max_length=120)
    to_name: str = Field(min_length=1, max_length=120)


class OverridesPut(BaseModel):
    items: list[OverrideIn]


class PrepPatch(BaseModel):
    done: bool


class PrepStepPatch(BaseModel):
    """Check off one item (a meal's step) inside a prep task."""
    recipe_id: int
    key: str = Field(min_length=1, max_length=40)
    done: bool


class RatingPut(BaseModel):
    """1 = thumbs up, -1 = thumbs down, 0 = clear."""
    rating: int = Field(ge=-1, le=1)


class PrepStepFeedbackPut(BaseModel):
    recipe_id: int
    key: str = Field(min_length=1, max_length=40)
    text: str = Field(default="", max_length=2000)
    category: str = Field(default="", max_length=120)  # the prep heading it was shown under
    auto: bool = True
    rating: int = Field(ge=-1, le=1)


# Why a prep item isn't worth doing ahead (#21). Logged with the 👎 for review.
PREP_REASONS = ReportCatalog.ids("prep")


class PrepTaskFeedbackPut(BaseModel):
    """👍/👎 on a whole prep item (every meal's step in it), with an optional reason and note for a 👎."""
    rating: int = Field(ge=-1, le=1)
    reason: str = Field(default="", pattern="^(|" + "|".join(PREP_REASONS) + ")$")
    note: str = Field(default="", max_length=500)


# Why a cook reports a recipe. Same ids in web/src/pages/Recipe.jsx and ios RecipeReportReason.
RECIPE_REPORT_REASONS = ReportCatalog.ids("recipe")


class RecipeReportCreate(BaseModel):
    """A cook reporting a problem with a recipe, with a reason and their own words."""
    reason: str = Field(pattern="^(" + "|".join(RECIPE_REPORT_REASONS) + ")$")
    note: str = Field(default="", max_length=1000)


# Bug reports and feature requests (#145). Same ids in web/src/pages/Feedback.jsx and ios FeedbackKind.
FEEDBACK_KINDS = ("bug", "feature")
FEEDBACK_STATUSES = ("new", "planned", "done", "declined")


class FeedbackCreate(BaseModel):
    """A cook reporting a bug or asking for a feature, in their own words."""
    kind: str = Field(pattern="^(bug|feature)$")
    note: str = Field(min_length=1, max_length=2000)
    # Where they were in the app, if the client knows (e.g. "recipes/12").
    screen: str = Field(default="", max_length=200)
    # Up to 3 screenshots as data URLs (JPEG, PNG or WebP, 5 MB each before encoding).
    screenshots: list[Annotated[str, Field(max_length=7_000_000)]] = Field(default_factory=list, max_length=3)
    # The last few screens they visited and errors the app hit, oldest first (web/src/trail.js).
    pages: list[Annotated[str, Field(max_length=200)]] = Field(default_factory=list, max_length=10)
    errors: list[Annotated[str, Field(max_length=500)]] = Field(default_factory=list, max_length=10)


class FeedbackStatusPut(BaseModel):
    status: str = Field(pattern="^(new|planned|done|declined)$")


# Why a grocery item is wrong. Same ids in web/src/pages/Grocery.jsx and ios IngredientReportReason.
INGREDIENT_REPORT_REASONS = ReportCatalog.ids("ingredient")


class IngredientReportCreate(BaseModel):
    """A cook reporting a problem with a grocery item, with a reason and their own words."""
    reason: str = Field(pattern="^(" + "|".join(INGREDIENT_REPORT_REASONS) + ")$")
    note: str = Field(default="", max_length=1000)


class ClientErrorCreate(BaseModel):
    """A crash the web app caught, with the trail of what led to it. No user text: nobody typed
    this, the app sent it, so the person never has to describe or even see the failure."""
    message: str = Field(default="", max_length=500)
    stack: str = Field(default="", max_length=4000)
    screen: str = Field(default="", max_length=200)
    pages: list[str] = Field(default_factory=list, max_length=10)
    errors: list[str] = Field(default_factory=list, max_length=10)


class PlanReportCreate(BaseModel):
    """A cook reporting a bad meal plan suggestion, in their own words."""
    note: str = Field(default="", max_length=1000)


class PrepMissingPut(BaseModel):
    """A recipe step the household says belongs in Weekend prep but wasn't listed (#21).
    added=False takes the suggestion back."""
    recipe_id: int
    key: str = Field(min_length=1, max_length=40)
    note: str = Field(default="", max_length=500)
    added: bool = True


class SubmissionCreate(BaseModel):
    kind: str = Field(pattern="^(photo|suggestion|review)$")
    body: str = Field(default="", max_length=2000)
    rating: int | None = Field(default=None, ge=1, le=5)
    photo_data: str = Field(default="", max_length=6_000_000)


class PlanCreate(BaseModel):
    title: str = Field(default="This week", min_length=1, max_length=80)
    start_date: date | None = None
    draft: bool = False
    source_plan_id: int | None = None
    meal_count: int | None = Field(default=None, ge=1, le=14)
    keep_current: bool = False


class PlacementPut(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    store: str | None = Field(default=None, max_length=40)
    aisle: str | None = Field(default=None, max_length=40)


class SuggestionResize(BaseModel):
    meal_count: int = Field(ge=1, le=14)


class SuggestionSwap(BaseModel):
    recipe_id: int | None = Field(default=None, gt=0)
