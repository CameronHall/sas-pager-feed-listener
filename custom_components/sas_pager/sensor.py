
from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from . import DISPATCH_NEW_MESSAGE


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up SAS Pager sensor from a config entry."""
    async_add_entities([SasPagerLastMessageSensor(hass, config_entry)])


class SasPagerLastMessageSensor(SensorEntity):
    """Sensor for the last SAS pager message."""
    
    _attr_name = "SAS Pager Last Message"
    _attr_icon = "mdi:message-alert"

    def __init__(self, hass: HomeAssistant, config_entry: ConfigEntry) -> None:
        """Initialize the sensor."""
        self.hass = hass
        self._config_entry = config_entry
        self._attr_unique_id = f"{config_entry.entry_id}_last_message"
        self._attr_native_value = None
        self._attr_extra_state_attributes = {}

    async def async_added_to_hass(self) -> None:
        """Handle entity added to hass."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, 
                DISPATCH_NEW_MESSAGE, 
                self._handle_update
            )
        )
        self._handle_update(self._config_entry.entry_id)

    @callback
    def _handle_update(self, entry_id: str) -> None:
        """Handle updated data from the listener."""
        if entry_id != self._config_entry.entry_id:
            return
            
        entry_data = self.hass.data.get(DOMAIN, {}).get(entry_id, {})
        msg = entry_data.get("last_message")
        
        if msg is None:
            self._attr_native_value = None
            self._attr_extra_state_attributes = {}
        else:
            self._attr_native_value = msg.headline
            self._attr_extra_state_attributes = msg.data
        
        self.async_write_ha_state()
