import pytest

from src.advisor import FertilizerAdvisor, InsufficientInput


@pytest.fixture(scope="module")
def adv():
    return FertilizerAdvisor()


def test_needs_crop(adv):
    with pytest.raises(InsufficientInput, match="crop"):
        adv.recommend({})


def test_needs_condition_when_doses_differ(adv):
    with pytest.raises(InsufficientInput, match="rainfed"):
        adv.recommend({"crop": "pearl_millet"})


def test_unverified_crop_gets_no_quantity(adv):
    with pytest.raises(InsufficientInput, match="No verified"):
        adv.recommend({"crop": "finger_millet"})


def test_pearl_millet_rainfed_quantities(adv):
    r = adv.recommend({"crop": "pearl_millet", "condition": "rainfed"})
    items = {i["product_key"]: i["kg_per_ha"] for i in r["recommended"]["items"]}
    assert items == {"dap": 43.5, "mop": 33.5, "urea": 70.0}
    assert r["recommended"]["supplies_kg_ha"] == {"N": 40.0, "P2O5": 20.0, "K2O": 20.0}
    assert r["area"]["assumed"] is True
    assert any("No soil test" in w for w in r["why"])


def test_area_in_acres(adv):
    r = adv.recommend({"crop": "pearl_millet", "condition": "rainfed", "area": 1, "area_unit": "acre"})
    urea = next(i for i in r["recommended"]["items"] if i["product_key"] == "urea")
    assert urea["kg_for_area"] == pytest.approx(28.5)


def test_split_sums_to_total(adv):
    r = adv.recommend({"crop": "pearl_millet", "condition": "irrigated"})
    sched = r["recommended"]["schedule"]
    urea = sum(i["kg_per_ha"] for s in sched for i in s["items"] if i["product"] == "Urea")
    assert urea == pytest.approx(113.5, abs=0.6)


def test_zero_k_dose_has_no_mop(adv):
    r = adv.recommend({"crop": "proso_millet"})
    assert "mop" not in {i["product_key"] for i in r["recommended"]["items"]}


def test_soil_ratings_and_deficiency_text(adv):
    r = adv.recommend({"crop": "pearl_millet", "condition": "rainfed", "N": 45, "P": 3, "K": 150})
    rt = r["soil_test"]["ratings"]
    assert (rt["N"]["rating"], rt["P"]["rating"], rt["K"]["rating"]) == ("Low", "Low", "High")
    assert r["soil_test"]["dose_adjusted"] is True
    assert r["crop"]["adjusted_dose_kg_ha"] == {"N": 50.0, "P2O5": 25.0, "K2O": 15.0}
    assert any(a.startswith("Nitrogen: soil reading is Low") for a in r["addresses"])
    assert any(a.startswith("Potassium: soil reading is High") for a in r["addresses"])


def test_different_soils_get_different_amounts(adv):
    def plan(n, p, k):
        r = adv.recommend({"crop": "pearl_millet", "condition": "rainfed", "N": n, "P": p, "K": k})
        return {i["product_key"]: i["kg_per_ha"] for i in r["recommended"]["items"]}
    poor, medium, rich = plan(10, 2, 20), plan(150, 8, 80), plan(300, 60, 400)
    assert poor != medium != rich
    assert poor["urea"] > medium["urea"] > rich["urea"]
    assert poor["dap"] > rich["dap"] and poor["mop"] > rich["mop"]


def test_untested_nutrient_keeps_standard_dose(adv):
    r = adv.recommend({"crop": "pearl_millet", "condition": "rainfed", "N": 10})
    assert r["crop"]["adjusted_dose_kg_ha"] == {"N": 50.0, "P2O5": 20.0, "K2O": 20.0}


def test_zero_dose_stays_zero_even_if_low(adv):
    r = adv.recommend({"crop": "proso_millet", "N": 150, "P": 15, "K": 5})
    assert r["crop"]["adjusted_dose_kg_ha"]["K2O"] == 0.0


def test_all_zero_npk_ignored(adv):
    r = adv.recommend({"crop": "pearl_millet", "condition": "rainfed", "N": 0, "P": 0, "K": 0})
    assert r["warnings"] and r["soil_test"]["tested"] == []


def test_abnormal_values_rejected(adv):
    with pytest.raises(InsufficientInput):
        adv.recommend({"crop": "pearl_millet", "condition": "rainfed", "N": 5000})
    with pytest.raises(InsufficientInput):
        adv.recommend({"crop": "pearl_millet", "condition": "rainfed", "ph": 14})


def test_acidic_soil_and_moisture_precautions(adv):
    r = adv.recommend({"crop": "pearl_millet", "condition": "rainfed", "ph": 5.2, "moisture_status": "Low"})
    text = " ".join(r["precautions"])
    assert "acidity" in text and "after rain or irrigation" in text


def test_purchase_links_are_search_only_without_prices(adv):
    r = adv.recommend({"crop": "pearl_millet", "condition": "rainfed"})
    for item in r["purchase"]["items"]:
        assert item["price"] is None and item["price_status"] == "not_verified"
        urls = [l["url"] for l in item["listings"]]
        assert urls[0].startswith("https://www.amazon.in/s?k=")
        assert urls[1].startswith("https://www.flipkart.com/search?q=")
