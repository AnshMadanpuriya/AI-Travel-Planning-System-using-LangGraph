// Present travel data without plumbing, provider diagnostics or invented quotes.
const labels={
  Outbound:'Outbound flight', Return:'Return flight', Stays:'Places to stay',
  Weather:'Weather', Places:'Things to do', Discovery:'Destination guide',
  Itinerary:'Suggested itinerary', Budget:'Trip budget', Route:'Driving comparison',
  Flights:'Flights',
};
export const travelLabel=agent=>labels[agent]||'Travel options';

const routeQuery=(path,params)=>{
  const query=new URLSearchParams();
  for(const [key,value] of Object.entries(params||{})){
    if((typeof value==='string'||typeof value==='number')&&String(value).length)query.set(key,String(value));
  }
  return path+(query.size?'?'+query.toString():'');
};

export function missingTravelOption(item){
  const a=item?.arguments||{},title=travelLabel(item?.agent);
  switch(item?.tool){
    case 'search_flights':
      return {title,text:'Live fares are not available for this search. You can search again for the same flight.',
        action:'Search flights',href:routeQuery('/flights',{origin:a.origin,destination:a.destination,departure:a.departure_date,travelers:a.adults,max_price:a.max_price_inr})};
    case 'search_hotels':
      return {title,text:'Live room prices are not available for these dates. Look for stays again or adjust your dates.',
        action:'Search stays',href:routeQuery('/stays',{destination:a.destination,departure:a.check_in_date,return_date:a.check_out_date,travelers:a.adults,max_price:a.max_price_per_night_inr})};
    case 'get_driving_route':
      return {title,text:'A verified driving route is not available for this journey. You can explore directions on a map.'};
    case 'get_weather_forecast':
      return {title,text:'Current conditions or a forecast are not available yet. Check again closer to your trip.',
        action:'Check weather',href:routeQuery('/weather',{destination:a.city,departure:a.start_date,return_date:a.end_date})};
    case 'search_local_places':
      return {title,text:'Explore the destination again to find more places to visit.',
        action:'Explore places',href:routeQuery('/experiences',{destination:a.destination,category:a.category})};
    case 'search_destination_guides':
      return {title,text:'The itinerary is ready. More destination information can be explored separately.',
        action:'Explore experiences',href:'/experiences'};
    default:
      return {title,text:'You can continue planning with the information already available.'};
  }
}

export function availableSources(evidence){
  return (Array.isArray(evidence)?evidence:[]).filter(item=>item?.status==='success').map(item=>{
    const result=item.result||{};
    const source=typeof result.source==='string'&&result.source.trim()?result.source.trim():'';
    return {
      title:travelLabel(item.agent),
      source:source||(item.execution==='local_fallback'?'Local calculation':item.tool==='build_smart_trip_budget'?'Budget calculated from available options':'Completed travel check'),
      checked:typeof result.checked_at_utc==='string'?result.checked_at_utc:'',
    };
  });
}
