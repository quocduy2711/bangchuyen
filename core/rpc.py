"""
RPC Handler for ThingsBoard Remote Procedure Calls.
Processes incoming RPC requests and dispatches to appropriate system actions.
"""
import logging
from typing import Optional, Callable, Dict, Any

logger = logging.getLogger(__name__)


class RPCHandler:
    """
    Handles incoming RPC requests from ThingsBoard.
    Maps RPC method names to handler functions and returns responses.
    """

    def __init__(self):
        self._method_handlers: Dict[str, Callable] = {}
        self._controller_ref = None  # Will be set by controller
        logger.info("RPC Handler initialized")

    def set_controller(self, controller):
        """
        Set reference to the main controller for executing commands.
        Must be called before processing any RPC requests.
        """
        self._controller_ref = controller
        self._register_default_methods()
        logger.info("Controller reference set, default RPC methods registered")

    def _register_default_methods(self):
        """Register the standard set of RPC methods."""
        self.register_method("start_machine", self._handle_start_machine)
        self.register_method("stop_machine", self._handle_stop_machine)
        self.register_method("set_mode", self._handle_set_mode)
        self.register_method("reset_alarm", self._handle_reset_alarm)
        self.register_method("reset_counters", self._handle_reset_counters)
        self.register_method("emergency_stop", self._handle_emergency_stop)
        self.register_method("get_status", self._handle_get_status)

    def register_method(self, method_name: str, handler: Callable):
        """
        Register a custom RPC method handler.
        
        Args:
            method_name: The RPC method name as sent by ThingsBoard.
            handler: Callable that accepts (params: dict) and returns a response dict.
        """
        self._method_handlers[method_name] = handler
        logger.debug(f"Registered RPC method: {method_name}")

    def process_request(self, request_id: str, method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Process an incoming RPC request.
        
        Args:
            request_id: The ThingsBoard RPC request ID.
            method: The RPC method name.
            params: Optional parameters dict.
        
        Returns:
            Response dict with at minimum {"success": bool, "message": str}.
        """
        logger.info(f"Processing RPC request: id={request_id}, method={method}, params={params}")
        
        if method not in self._method_handlers:
            error_msg = f"Unknown RPC method: {method}"
            logger.warning(error_msg)
            return {"success": False, "error": error_msg}
        
        try:
            handler = self._method_handlers[method]
            response = handler(params or {})
            logger.info(f"RPC {method} completed: {response}")
            return response
        except Exception as exc:
            error_msg = f"RPC handler error for {method}: {exc}"
            logger.error(error_msg, exc_info=True)
            return {"success": False, "error": error_msg}

    # ──────────────────────────────────────────────
    # Default RPC Method Handlers
    # ──────────────────────────────────────────────

    def _handle_start_machine(self, params: dict) -> dict:
        """Handle 'start_machine' RPC: Start the conveyor system."""
        if self._controller_ref is None:
            return {"success": False, "error": "Controller not initialized"}
        try:
            self._controller_ref.start()
            return {"success": True, "message": "Machine started"}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def _handle_stop_machine(self, params: dict) -> dict:
        """Handle 'stop_machine' RPC: Stop the conveyor system."""
        if self._controller_ref is None:
            return {"success": False, "error": "Controller not initialized"}
        try:
            self._controller_ref.stop()
            return {"success": True, "message": "Machine stopped"}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def _handle_set_mode(self, params: dict) -> dict:
        """Handle 'set_mode' RPC: Switch between auto and manual mode."""
        if self._controller_ref is None:
            return {"success": False, "error": "Controller not initialized"}
        
        mode = params.get("mode", "").lower()
        if mode not in ("auto", "manual"):
            return {"success": False, "error": f"Invalid mode: {mode}. Must be 'auto' or 'manual'"}
        
        try:
            self._controller_ref.set_mode(mode)
            return {"success": True, "message": f"Mode set to {mode}"}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def _handle_reset_alarm(self, params: dict) -> dict:
        """Handle 'reset_alarm' RPC: Clear active alarms and resume operation."""
        if self._controller_ref is None:
            return {"success": False, "error": "Controller not initialized"}
        try:
            self._controller_ref.reset_alarms()
            return {"success": True, "message": "Alarms reset"}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def _handle_reset_counters(self, params: dict) -> dict:
        """Handle 'reset_counters' RPC: Reset all product counters to zero."""
        if self._controller_ref is None:
            return {"success": False, "error": "Controller not initialized"}
        try:
            self._controller_ref.reset_counters()
            return {"success": True, "message": "Counters reset"}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def _handle_emergency_stop(self, params: dict) -> dict:
        """Handle 'emergency_stop' RPC: Trigger emergency stop."""
        if self._controller_ref is None:
            return {"success": False, "error": "Controller not initialized"}
        try:
            self._controller_ref.trigger_emergency()
            return {"success": True, "message": "Emergency stop activated"}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def _handle_get_status(self, params: dict) -> dict:
        """Handle 'get_status' RPC: Return current system status."""
        if self._controller_ref is None:
            return {"success": False, "error": "Controller not initialized"}
        try:
            status = self._controller_ref.get_full_status()
            return {"success": True, **status}
        except Exception as exc:
            return {"success": False, "error": str(exc)}
