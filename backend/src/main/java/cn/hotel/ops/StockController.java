package cn.hotel.ops;

import java.util.*;
import jakarta.validation.Valid;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/properties/{propertyId}")
class StockController {
    private final StockService stock;
    StockController(StockService stock){this.stock=stock;}
    @GetMapping("/stock") Map<String,Object> list(@PathVariable UUID propertyId){return stock.list(propertyId);}
    @GetMapping("/stock-movements") List<Map<String,Object>> history(@PathVariable UUID propertyId){return stock.history(propertyId);}
    @PostMapping("/stock-movements") Map<String,Object> move(@PathVariable UUID propertyId,@RequestHeader(value="Idempotency-Key",required=false)String key,@Valid @RequestBody StockService.Movement r){return stock.move(propertyId,key,r);}
}
