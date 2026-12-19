from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import UnitOfEnergy

from .const import CONF_EV_SENSOR, DOMAIN, settings
from .entity import RecallEntity


async def async_setup_entry(hass, entry, async_add_entities):
    c = hass.data[DOMAIN][entry.entry_id]
    ents = [ExtraCost(c), ExtraEnergy(c)]
    if settings(entry).get(CONF_EV_SENSOR):
        ents.append(EvShare(c))
    async_add_entities(ents)


class ExtraCost(RecallEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_suggested_display_precision = 2

    def __init__(self, c):
        super().__init__(c, "extra_cost")
        self._attr_native_unit_of_measurement = c.hass.config.currency

    @property
    def native_value(self):
        return round(self.coordinator.data.net, 2)

    @property
    def extra_state_attributes(self):
        r = self.coordinator.data
        return {"gross": round(r.gross, 2), "bias_per_day": round(r.bias_per_day, 2),
                "calibrated": r.calibrated, "calibration_days": round(r.calibration_days, 1),
                "counted_days": round(r.counted_days, 1), "skipped_hours": r.skipped_hours,
                "last_hour": r.last_hour.isoformat() if r.last_hour else None}


class ExtraEnergy(RecallEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_suggested_display_precision = 1

    def __init__(self, c):
        super().__init__(c, "extra_energy")

    @property
    def native_value(self):
        return round(self.coordinator.data.extra_kwh, 2)


class EvShare(RecallEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_suggested_display_precision = 2

    def __init__(self, c):
        super().__init__(c, "ev_share")
        self._attr_native_unit_of_measurement = c.hass.config.currency

    @property
    def native_value(self):
        return round(self.coordinator.data.ev_cost or 0.0, 2)
