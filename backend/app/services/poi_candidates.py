"""POI 数据转换与景点、食宿候选排序。"""

import re
from math import asin, cos, isfinite, radians, sin, sqrt

from ..models.schemas import Attraction, Hotel, Location


def poi_location(poi: dict) -> Location | None:
    value = poi.get("location")
    if not isinstance(value, str):
        return None
    try:
        longitude, latitude = (float(part) for part in value.split(","))
        if -180 <= longitude <= 180 and -90 <= latitude <= 90:
            return Location(longitude=longitude, latitude=latitude)
    except (TypeError, ValueError):
        return None


def poi_address(poi: dict) -> str:
    value = poi.get("address")
    return value if isinstance(value, str) else ""


def normalized_text(value):
    return value.strip() if isinstance(value, str) else ""


def positive_number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if isfinite(number) and number > 0 else None


def poi_business(poi):
    metadata = poi.get("business")
    return metadata if isinstance(metadata, dict) else poi


def distance_meters(origin, target):
    if not origin or not target:
        return float("inf")
    lat1, lat2 = radians(origin.latitude), radians(target.latitude)
    delta = radians(target.longitude - origin.longitude)
    h = sin((lat2 - lat1) / 2)**2 + cos(lat1) * cos(lat2) * sin(delta / 2)**2
    return round(12_742_000 * asin(sqrt(max(0, min(1, h)))))


def nearby_hotel_candidates(pois, stop, preferred=None):
    ranked = sorted((distance_meters(poi_location(p), stop), index, p) for index, p in enumerate(pois))
    nearby = [p for distance, _, p in ranked if not stop or distance <= 5000]
    # 同距离段内保留规划 Agent 的偏好，跨区候选不会进入结果。
    if stop and nearby and preferred in nearby:
        nearest = distance_meters(poi_location(nearby[0]), stop)
        if distance_meters(poi_location(preferred), stop) <= nearest + 500:
            nearby.remove(preferred)
            nearby.insert(0, preferred)
    return nearby[:4]


def hotel_from_poi(poi, first_stop=None):
    business = poi_business(poi)
    rating = positive_number(business.get("rating"))
    location = poi_location(poi)
    meters = distance_meters(location, first_stop)
    distance = (f"{meters} 米" if meters < 1000 else f"{meters/1000:.1f} 公里") if isfinite(meters) else ""
    return Hotel(poi_id=poi["id"], name=poi["name"], address=poi_address(poi), location=location,
                 type=normalized_text(poi.get("type")).split(";")[-1] or "住宿",
                 rating=str(rating) if rating and rating <= 5 else "",
                 distance=distance,
                 reference_cost=positive_number(business.get("cost")))


def attraction_from_poi(poi):
    category = normalized_text(poi.get("type")).split(";")[-1] or "景点"
    photos = [normalized_text(photo.get("url")) for photo in poi.get("photos", [])
              if isinstance(photo, dict) and normalized_text(photo.get("url")).startswith("https://")] if isinstance(poi.get("photos"), list) else []
    area = normalized_text(poi_business(poi).get("business_area"))
    description = f"高德分类：{category}" + (f" · 所在商圈：{area}" if area else "")
    return Attraction(name=poi["name"], address=poi_address(poi), location=poi_location(poi),
                      visit_duration=120, description=description, photos=photos,
                      category=category, poi_id=poi["id"])


# 只对有时间区间的记录做时段筛选。遇到分日营业表时保留备选并由页面显示原文。
def _meal_availability(poi, hour):
    hours = normalized_text(poi_business(poi).get("opentime_week"))
    slots = re.findall(r"(\d{1,2}):(\d{2})\s*[-–—至]\s*(\d{1,2}):(\d{2})", hours)
    if not slots:
        return None
    for sh, sm, eh, em in slots:
        start, end = int(sh) * 60 + int(sm), int(eh) * 60 + int(em)
        target = hour * 60
        within_hours = start <= target < end if end >= start else target >= start or target < end
        if within_hours:
            return True
    return False


def rank_meals(pois, stop, hour, preferred=None):
    ranked = []
    for poi in pois:
        availability = _meal_availability(poi, hour)
        if availability is False:
            continue
        distance = distance_meters(poi_location(poi), stop)
        ranked.append((availability is None, distance, poi))
    ranked.sort(key=lambda row: row[:2])
    if ranked and preferred is not None:
        for index, (unknown, distance, poi) in enumerate(ranked):
            if poi == preferred and unknown == ranked[0][0] and distance <= ranked[0][1] + 500:
                ranked.insert(0, ranked.pop(index))
                break
    return [poi for _, _, poi in ranked]


def valid_pois(rows):
    """按高德 POI ID 去重，只保留有名称和合法坐标的候选。"""
    return list({poi["id"]: poi for poi in rows
                 if poi.get("id") and poi.get("name") and poi_location(poi)}.values())
