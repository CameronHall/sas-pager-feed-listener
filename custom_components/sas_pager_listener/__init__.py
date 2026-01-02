
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .const import DOMAIN, EVENT_PAGER_MESSAGE, CONF_USERNAME, CONF_PASSWORD
from .sas_websocket_listener import AsyncSignalRListener, SASConfig, CFAMessageParser

_LOGGER = logging.getLogger(__name__)
DISPATCH_NEW_MESSAGE = f"{DOMAIN}_new_message"


@dataclass
class PagerMessage:
    raw: str
    headline: str
    data: dict[str, Any]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up SAS Pager from a config entry."""
    hass.data.setdefault(DOMAIN, {})

    # Store the config entry data
    hass.data[DOMAIN][entry.entry_id] = {
        "config": entry.data,
        "last_message": None,
        "listener": None,
    }

    # Create SAS config from entry data
    config = SASConfig(
        username=entry.data[CONF_USERNAME],
        password=entry.data[CONF_PASSWORD]
    )

    # Create message handler
    async def handle_message(msg: dict) -> None:
        """Handle incoming SAS messages."""
        await _handle_sas_message(hass, entry, msg)

    # Create and start the SAS listener
    listener = AsyncSignalRListener(config, on_message=handle_message)
    hass.data[DOMAIN][entry.entry_id]["listener"] = listener

    try:
        await listener.start()
        _LOGGER.info("SAS listener started successfully for user: %s", entry.data[CONF_USERNAME])
    except Exception as e:
        _LOGGER.error("Failed to start SAS listener: %s", e)
        return False

    # Set up the sensor platform
    await hass.config_entries.async_forward_entry_setups(entry, ["sensor"])

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    # Stop the SAS listener
    listener = hass.data[DOMAIN][entry.entry_id].get("listener")
    if listener:
        try:
            await listener.stop()
            _LOGGER.info("SAS listener stopped for user: %s", entry.data[CONF_USERNAME])
        except Exception as e:
            _LOGGER.error("Error stopping SAS listener: %s", e)

    # Unload platforms
    unload_ok = await hass.config_entries.async_unload_platforms(entry, ["sensor"])

    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id)

    return unload_ok


async def _handle_sas_message(hass: HomeAssistant, entry: ConfigEntry, msg: dict) -> None:
    """Handle incoming SAS message and process it."""
    tz = ZoneInfo(hass.config.time_zone or "Australia/Melbourne")

    try:
        # Filter for emergency messages (same logic as in listener.py)
        if 'type' not in msg or msg['type'] != 1:
            return

        if 'arguments' not in msg or len(msg['arguments']) < 3:
            return

        message = msg['arguments'][2][0]
        if message['messageType'] != 'EMERGENCY':
            return

        # Parse the message
        parser = CFAMessageParser()
        parsed_message = parser.parse(message['messageText'])

        # Create headline from parsed data
        headline = _build_headline(parsed_message)

        # Get parsed message data safely
        parsed_data = {}
        if hasattr(parsed_message, '__dict__') and parsed_message.__dict__:
            parsed_data = parsed_message.__dict__

        # Create PagerMessage
        pager_msg = PagerMessage(
            raw=message['messageText'],
            headline=headline,
            data={
                **parsed_data,
                "raw": message['messageText'],
                "headline": headline,
                "ts": datetime.now(tz).isoformat(),
                "messageType": message['messageType'],
            },
        )

        # Store and dispatch the message
        hass.data[DOMAIN][entry.entry_id]["last_message"] = pager_msg
        hass.bus.async_fire(EVENT_PAGER_MESSAGE, pager_msg.data)
        async_dispatcher_send(hass, DISPATCH_NEW_MESSAGE, entry.entry_id)

        _LOGGER.info("Processed SAS emergency message: %s", headline)

    except Exception as e:
        _LOGGER.exception("Error processing SAS message: %s", e)


def _build_headline(parsed_message) -> str:
    """Build a headline from parsed message data."""
    if hasattr(parsed_message, 'incident_type') and hasattr(parsed_message, 'location'):
        return f"{parsed_message.incident_type} - {parsed_message.location}"
    elif hasattr(parsed_message, 'incident_type'):
        return str(parsed_message.incident_type)
    else:
        return "SAS Emergency Message"
