"""计算当天步行路线，所有距离、用时和几何均取自高德。"""
from itertools import permutations

import httpx

from ..models.schemas import DayPlan, WalkingLeg


def walk_day(day: DayPlan, amap, optimize=False, locked=()):
    stops = day.attractions
    order = tuple(range(len(stops)))
    cache = {}

    def leg(a, b):
        if (a, b) in cache:
            return cache[a, b]
        start, end = stops[a], stops[b]
        result = WalkingLeg(origin=start.name, destination=end.name)
        def coords(stop):
            return f"{stop.location.longitude},{stop.location.latitude}"
        try:
            data = amap._get("https://restapi.amap.com/v3/direction/walking",
                             origin=coords(start), destination=coords(end))
            path = data["route"]["paths"][0]
            points = []
            for step in path["steps"]:
                for pair in step["polyline"].split(";"):
                    lng, lat = map(float, pair.split(","))
                    points.append((lng, lat))
            if len(points) >= 2:
                result = WalkingLeg(origin=start.name, destination=end.name,
                                    meters=int(path["distance"]), seconds=int(path["duration"]), path=points)
        except (httpx.HTTPError, KeyError, ValueError, TypeError, IndexError, RuntimeError):
            pass
        cache[a, b] = result
        return result

    def measure(sequence):
        legs = [leg(a, b) for a, b in zip(sequence, sequence[1:])]
        distance = sum(item.meters for item in legs) if all(item.meters is not None for item in legs) else None
        return legs, distance

    legs, baseline = measure(order)
    best, distance = order, baseline
    if optimize and baseline is not None and 2 <= len(order) <= 3:
        for candidate in permutations(order):
            if any(candidate[i] != i for i in locked):
                continue
            alternative, length = measure(candidate)
            if length is not None and length < distance:
                best, legs, distance = candidate, alternative, length
    day.attractions = [stops[i] for i in best]
    day.walking_legs = legs
    day.saved_meters = (baseline - distance) if baseline is not None else 0
    if best != order:
        day.description = "游览：" + "、".join(stop.name for stop in day.attractions)
    return day
