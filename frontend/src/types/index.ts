// 类型定义

export interface Location {
  longitude: number
  latitude: number
}

export interface Attraction {
  poi_id?: string
  name: string
  address: string
  location: Location
  visit_duration: number
  description: string
  category?: string
  rating?: number
  photos?: string[]
  image_url?: string
  ticket_price?: number
}

export interface Meal {
  reference_cost?: number | null
  opening_hours?: string | null
  type: 'breakfast' | 'lunch' | 'dinner' | 'snack'
  name: string
  address?: string
  location?: Location
  description?: string
  estimated_cost?: number
}

export interface Hotel {
  poi_id?: string
  reference_cost?: number | null
  name: string
  address: string
  location?: Location
  price_range: string
  rating: string
  distance: string
  type: string
  estimated_cost?: number
}

export interface Budget {
  ceiling?: number | null
  total_attractions: number
  total_hotels: number
  total_meals: number
  total_transportation: number
  total: number
}

export interface DayPlan {
  walking_legs?: {origin:string; destination:string; meters:number|null; seconds:number|null; path:[number,number][]}[]
  saved_meters?:number
  date: string
  day_index: number
  description: string
  transportation: string
  accommodation: string
  hotel?: Hotel
  hotel_options?: Hotel[]
  attractions: Attraction[]
  meal_options?: Meal[]
  meals: Meal[]
}

export interface WeatherInfo {
  date: string
  day_weather: string
  night_weather: string
  day_temp: number
  night_temp: number
  wind_direction: string
  wind_power: string
}

export interface TripPlan {
  include_final_night?: boolean
  replay?:boolean
  city: string
  start_date: string
  end_date: string
  days: DayPlan[]
  weather_info: WeatherInfo[]
  overall_suggestions: string
  budget?: Budget
  is_fallback?:boolean
}

export interface TripFormData {
  include_final_night?: boolean
  budget_limits?: { ceiling:number; attractions:number; hotels:number; meals:number; transportation:number }
  city: string
  start_date: string
  end_date: string
  travel_days: number
  transportation: string
  accommodation: string
  preferences: string[]
  free_text_input: string
}
