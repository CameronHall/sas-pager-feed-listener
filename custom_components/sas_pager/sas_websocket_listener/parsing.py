"""Message parsing components for extracting structured data from messageText."""

from dataclasses import dataclass, field
from typing import List, Optional, Protocol, Dict


# CFA Incident Type Mapping
# Maps incident type codes to their full spoken descriptions
INCIDENT_TYPE_MAPPING: Dict[str, List[str]] = {
    # Structure/Fire Related
    "STRU": ["Structure", "Fire"],
    "INCI": ["Incident", "Response"],
    "ALAR": ["Alarm", "Response"],
    "HIAR": ["High", "Angle", "Rescue"],
    
    # Gas & Service
    "G&S": ["Gas", "and", "Service"],
    
    # Rescue Related
    "RESC": ["Rescue"],
    "RESS": ["Rescue", "Service"],  # Alternative rescue code
    
    # Non-Structural
    "NOST": ["Non", "Structure", "Fire"],
    
    # Administrative/Other
    "ADMIN": ["Administrative", "Message"],
    "ADMIN1": ["Administrative", "Message"],  # Full code variant
    "TEST": ["Test", "Message"],
    "TEST1": ["Test", "Message"],  # Full code variant
    "TEST2": ["Test", "Message"],  # Full code variant
}


@dataclass
class ParsedData:
    """Structured data extracted from CFA alert messageText."""
    
    address: Optional[str] = None
    """Street address and suburb (e.g., '4 RAILWAY AV MERBEIN')"""
    
    cross_streets: Optional[str] = None
    """Cross streets indicated by / and // (e.g., '/BOX ST //KENDALL LANE')"""
    
    map_reference: Optional[str] = None
    """Map grid reference (e.g., 'SVNW 8261 D3')"""
    
    coordinates: Optional[str] = None
    """Coordinate reference in parentheses (e.g., '978188')"""
    
    units: List[str] = field(default_factory=list)
    """List of responding unit identifiers (e.g., ['CMERB', 'CMILD', 'P72A'])"""
    
    incident_type_code: Optional[str] = None
    """CFA incident type code (e.g., 'INCI', 'STRU', 'G&S')"""
    
    response_code: Optional[str] = None
    """CFA response code extracted from incident type (e.g., 'C1', 'C3')"""
    
    incident_type_description: Optional[List[str]] = None
    """Full spoken description of the incident type (e.g., ['Incident', 'Response'])"""
    
    incident_description: Optional[str] = None
    """Incident description text (e.g., 'GAS LEAK', 'HOUSE FIRE')"""
    
    incident_id: Optional[str] = None
    """Unique incident identifier (e.g., 'F251204491')"""
    
    initial_brigade: Optional[str] = None
    """Initial brigade code after ALERT (e.g., 'MERB1')"""
    
    safety_notes: Optional[str] = None
    """Safety notes enclosed in asterisks (e.g., '* SAFETY NOTE - HIGH FUEL LOAD *')"""
    
    raw_text: str = ""
    """Original messageText that was parsed"""


class MessageParser(Protocol):
    """Protocol for message parsers.
    
    This protocol defines the interface that all message parsers must implement.
    Parsers are responsible for extracting structured data from unstructured
    messageText fields in pager messages.
    
    Implementations should handle edge cases gracefully:
    - Empty or None messageText should return ParsedData with empty/None fields
    - Malformed text should extract what is possible and set remaining fields to None/empty
    - Special characters and encoding issues should be handled without raising exceptions
    
    Example:
        class CustomParser:
            def parse(self, message_text: str) -> ParsedData:
                # Custom parsing logic
                return ParsedData(location="...", units=[...], incident_type="...")
        
        # Use with SignalRListener
        listener = SignalRListener(config, message_parser=CustomParser())
    """
    
    def parse(self, message_text: str) -> ParsedData:
        """Parse messageText and extract structured data.
        
        This method should extract location, responding units, and incident type
        information from the unstructured message text. The implementation should
        be robust and handle various message formats gracefully.
        
        Args:
            message_text: The unstructured message text to parse. May be empty or None.
            
        Returns:
            ParsedData containing extracted information. Fields that could not be
            extracted should be set to None (for optional fields) or empty list
            (for the units field).
            
        Raises:
            May raise exceptions for invalid input - the MessageEnhancer will catch
            these and handle them gracefully by returning the original message unchanged.
            However, implementations should prefer returning ParsedData with empty/None
            fields rather than raising exceptions when possible.
            
        Note:
            The raw_text field of the returned ParsedData should contain the original
            message_text that was parsed.
        """
        ...


import re
from typing import Dict


class CFAMessageParser:
    """Parser for CFA (Country Fire Authority) alert format messages.
    
    This parser is specifically designed to extract structured data from CFA alert
    messages that follow the standardized format:
    
    ALERT [BRIGADE] [TYPE_CODE] [DESCRIPTION] [ADDRESS] [CROSS_STREETS] [MAP_REF] 
    [COORDS] [NOTES] [UNITS] [INCIDENT_ID]
    
    Example CFA alert:
    ALERT MERB1 INCIC1 GAS LEAK 4 RAILWAY AV MERBEIN /BOX ST //KENDALL LANE 
    SVNW 8261 D3 (978188) AFP CMERB CMILD P72A F251204491
    
    The parser handles edge cases gracefully:
    - Empty or None messageText returns ParsedData with empty/None fields
    - Malformed text extracts what is possible
    - Special characters are handled without raising exceptions
    - Non-ALERT messages are processed with partial extraction
    
    Example:
        parser = CFAMessageParser()
        parsed = parser.parse("ALERT MERB1 INCIC1 GAS LEAK 4 RAILWAY AV MERBEIN...")
        print(parsed.address)  # "4 RAILWAY AV MERBEIN"
        print(parsed.units)    # ["CMERB", "CMILD", "P72A"]
    """
    
    def __init__(self):
        """Initialize parser for CFA alert format.
        
        The CFA format is fixed and standardized, so no customization
        parameters are needed.
        """
        pass

    
    def parse(self, message_text: str) -> ParsedData:
        """Parse CFA alert format messageText.
        
        Expected format:
        ALERT [BRIGADE] [TYPE_CODE] [DESCRIPTION] [ADDRESS] [CROSS_STREETS] 
        [MAP_REF] [COORDS] [NOTES] [UNITS] [INCIDENT_ID]
        
        Example:
        ALERT MERB1 INCIC1 GAS LEAK 4 RAILWAY AV MERBEIN /BOX ST //KENDALL LANE 
        SVNW 8261 D3 (978188) AFP CMERB CMILD P72A F251204491
        
        Returns ParsedData with None/empty values for fields that couldn't be extracted.
        
        Args:
            message_text: The CFA alert message text to parse. May be empty or None.
            
        Returns:
            ParsedData containing extracted CFA alert information. Fields that could
            not be extracted are set to None (for optional fields) or empty list (for units).
            
        Note:
            This method handles all edge cases gracefully and never raises exceptions
            for malformed input. Special characters and encoding issues are handled
            transparently.
        """
        # Handle empty or None messageText by returning ParsedData with empty values
        if not message_text:
            return ParsedData(raw_text="")
        
        # Extract address
        address = self._extract_address(message_text)
        
        # Extract cross streets
        cross_streets = self._extract_cross_streets(message_text)
        
        # Extract map reference
        map_reference = self._extract_map_reference(message_text)
        
        # Extract coordinates
        coordinates = self._extract_coordinates(message_text)
        
        # Extract units
        units = self._extract_units(message_text)
        
        # Extract incident type code and response code
        incident_type_code, response_code = self._extract_incident_type_and_response_code(message_text)
        
        # Extract incident description
        incident_description = self._extract_incident_description(message_text)
        
        # Extract incident ID
        incident_id = self._extract_incident_id(message_text)
        
        # Extract initial brigade
        initial_brigade = self._extract_initial_brigade(message_text)
        
        # Extract safety notes
        safety_notes = self._extract_safety_notes(message_text)
        
        # Resolve incident type description
        incident_type_description = self._resolve_incident_type_description(incident_type_code)
        
        return ParsedData(
            address=address,
            cross_streets=cross_streets,
            map_reference=map_reference,
            coordinates=coordinates,
            units=units,
            incident_type_code=incident_type_code,
            response_code=response_code,
            incident_type_description=incident_type_description,
            incident_description=incident_description,
            incident_id=incident_id,
            initial_brigade=initial_brigade,
            safety_notes=safety_notes,
            raw_text=message_text
        )
    
    def _extract_address(self, text: str) -> Optional[str]:
        """Extract street address and suburb from CFA alert format.
        
        Pattern: [NUMBER] [STREET_NAME] [SUBURB]
        Example: "4 RAILWAY AV MERBEIN"
        
        Also handles "CNR" patterns for intersections.
        
        Address ends at cross street indicator (/) or map reference.
        
        Args:
            text: The CFA alert message text to extract address from.
            
        Returns:
            The extracted address string, or None if no address found.
        """
        if not text:
            return None
        
        # Look for pattern: number + street + suburb, ending at / or map ref
        # Street types: ST, RD, AV, AVE, AVENUE, DR, DRIVE, CT, COURT, LANE, PL, PLACE, 
        # CR, CRESCENT, HWY, HIGHWAY, FWY, FREEWAY, BVD, BOULEVARD, TRL, TRAIL, WAY, 
        # GR, GROVE, WALK, RISE, RTT, ROUTE
        match = re.search(
            r'(\d+[A-Z]?\s+[A-Z\s]+?(?:ST|RD|AV|AVE|AVENUE|DR|DRIVE|CT|COURT|LANE|PL|PLACE|CR|CRESCENT|HWY|HIGHWAY|FWY|FREEWAY|BVD|BOULEVARD|TRL|TRAIL|WAY|GR|GROVE|WALK|RISE|RTT|ROUTE)\s+[A-Z\s]+?)(?=\s*/|\s+[A-Z]{2,4}\s+\d+|\s+M\s+\d+)',
            text,
            re.IGNORECASE
        )
        if match:
            return match.group(1).strip()
        
        # Alternative: CNR pattern for intersections
        match = re.search(r'(CNR\s+[A-Z\s/]+?)(?=\s+[A-Z]{2,4}\s+\d+|\s+M\s+\d+)', text)
        if match:
            return match.group(1).strip()
        
        return None
    
    def _extract_cross_streets(self, text: str) -> Optional[str]:
        """Extract cross streets indicated by / and //.
        
        Pattern: /[STREET1] //[STREET2]
        Example: "/BOX ST //KENDALL LANE"
        
        Cross streets are indicated by single slash (/) for the first cross street
        and double slash (//) for the second cross street in CFA alert format.
        
        Args:
            text: The CFA alert message text to extract cross streets from.
            
        Returns:
            The extracted cross streets string, or None if no cross streets found.
        """
        if not text:
            return None
        
        # Look for pattern: /[STREET1] //[STREET2]
        # Cross streets end at map reference (region code + number) or coordinates
        match = re.search(r'(/[A-Z\s]+//[A-Z\s]+?)(?=\s+[A-Z]{2,4}\s+\d+|\s+M\s+\d+|\s+\()', text)
        if match:
            return match.group(1).strip()
        
        return None
    
    def _extract_map_reference(self, text: str) -> Optional[str]:
        """Extract map grid reference from CFA alert format.
        
        Pattern: [REGION] [NUMBER] [GRID]
        Examples: "SVNW 8261 D3", "M 110 J8", "SVC 8211 H5"
        
        The map reference consists of:
        - Region code: 1-4 uppercase letters (e.g., SVNW, M, SVC, SVNE)
        - Number: digits, optionally followed by a letter (e.g., 8261, 110, 8211A)
        - Grid: letter followed by digit(s) (e.g., D3, J8, H5, A1)
        
        Args:
            text: The CFA alert message text to extract map reference from.
            
        Returns:
            The extracted map reference string, or None if no map reference found.
        """
        if not text:
            return None
        
        # Look for pattern: [REGION] [NUMBER] [GRID]
        # Region: 1-4 uppercase letters
        # Number: digits optionally followed by a letter
        # Grid: letter followed by digit(s)
        match = re.search(r'([A-Z]{1,4}\s+\d+[A-Z]?\s+[A-Z]\d+)', text)
        if match:
            return match.group(1)
        
        return None
    
    def _extract_coordinates(self, text: str) -> Optional[str]:
        """Extract coordinate reference in parentheses.
        
        Pattern: ([NUMBER])
        Example: "(978188)"
        
        Coordinates in CFA alerts are typically 6-digit numbers enclosed in parentheses.
        The parentheses are not included in the returned value.
        
        Args:
            text: The CFA alert message text to extract coordinates from.
            
        Returns:
            The extracted coordinate reference string (without parentheses), 
            or None if no coordinates found.
        """
        if not text:
            return None
        
        # Look for pattern: (6-digit number)
        match = re.search(r'\((\d{6})\)', text)
        if match:
            return match.group(1)
        
        return None
    
    def _extract_incident_type_and_response_code(self, text: str) -> tuple[Optional[str], Optional[str]]:
        """Extract CFA incident type code and response code.
        
        Pattern: ALERT [BRIGADE] [TYPE_CODE]
        Examples: STRUC1, INCIC1, G&SC1, RESCC1, ALARC1, NOSTC1, NOSTC3, HIARC1
        
        The incident type code appears after the initial brigade code in CFA alerts.
        It typically consists of uppercase letters (possibly including &) followed by
        a digit and optionally more letters/digits.
        
        Response codes end in C1 or C3 (e.g., INCIC1 -> incident_type="INCI", response_code="C1")
        
        Args:
            text: The CFA alert message text to extract incident type code from.
            
        Returns:
            Tuple of (incident_type_code, response_code). Both can be None if not found.
            For codes ending in C1/C3, the base type and response code are separated.
            For other codes, the full code is returned as incident_type_code with None response_code.
        """
        if not text:
            return None, None
        
        # Look for pattern: ALERT [BRIGADE] [TYPE_CODE]
        # Brigade: alphanumeric (e.g., MERB1, MILD1)
        # Type code: uppercase letters (possibly with &) followed by digit(s) and optional letters
        # Examples: STRUC1, INCIC1, G&SC1, RESCC1, ALARC1, NOSTC1, NOSTC3, HIARC1
        match = re.match(r'ALERT\s+[A-Z0-9]+\s+([A-Z&]+\d+[A-Z]*)', text)
        if match:
            full_code = match.group(1)
            
            # Check if it ends with C1 or C3 (response codes)
            if full_code.endswith('C1'):
                base_type = full_code[:-2]  # Remove 'C1'
                response_code = 'C1'
                return base_type, response_code
            elif full_code.endswith('C3'):
                base_type = full_code[:-2]  # Remove 'C3'
                response_code = 'C3'
                return base_type, response_code
            else:
                # No response code, return full code as incident type
                return full_code, None
        
        return None, None
    
    def _extract_incident_description(self, text: str) -> Optional[str]:
        """Extract incident description text after type code.
        
        Pattern: ALERT [BRIGADE] [TYPE_CODE] [DESCRIPTION] [ADDRESS]
        Examples: "GAS LEAK", "HOUSE FIRE", "VEHICLE ACCIDENT - POSS PERSON TRAPPED"
        
        The description appears after the incident type code and before the address.
        Description ends when we hit:
        - A street address (number + street name)
        - Cross street indicators (/)
        - Map reference patterns
        
        Args:
            text: The CFA alert message text to extract incident description from.
            
        Returns:
            The extracted incident description string, or None if no description found.
        """
        if not text:
            return None
        
        # Match: ALERT [BRIGADE] [TYPE_CODE] [DESCRIPTION...]
        # Description continues until we hit an address pattern or cross streets
        # Address patterns: number + street type, or CNR, or cross streets (/)
        # We use a non-greedy match and look ahead for address indicators
        match = re.match(
            r'ALERT\s+[A-Z0-9]+\s+[A-Z&]+\d+[A-Z]*\s+(.+?)(?=\s+\d+\s+[A-Z]|\s+CNR\s+|\s*/)',
            text
        )
        if match:
            description = match.group(1).strip()
            return description if description else None
        
        return None
    
    def _extract_units(self, text: str) -> List[str]:
        r"""Extract responding unit identifiers from CFA alert format.
        
        Patterns:
        - Brigade codes: C[A-Z]{3,4} (e.g., CMERB, CMILD)
        - Pumper codes: P\d+[A-Z]? (e.g., P72A, P88)
        - Tanker codes: [A-Z]+T\d+ (e.g., WHNUT1, NKAHT1)
        - Rescue codes: R\d+ (e.g., R87)
        - Helicopter codes: HEL\d+ (e.g., HEL346)
        - Air codes: AIR[A-Z]+ (e.g., AIRSEA, AIRBRT)
        - Bomber codes: BOM\d+, BDG\d+ (e.g., BOM354, BDG384)
        - FGD codes: FGD\d+ (e.g., FGD540)
        - Special codes: AFP, AFPR, AFEM, FP
        
        Units appear after coordinates and before incident ID in CFA format.
        
        Args:
            text: The CFA alert message text to extract units from.
            
        Returns:
            List of unique unit identifiers. Returns empty list if no units found.
        """
        if not text:
            return []
        
        units = []
        
        # Find the section after coordinates/map ref and before incident ID
        # Look for patterns after the coordinate reference
        match = re.search(r'\(\d{6}\)\s+(.+?)\s+F\d{9}', text)
        if match:
            unit_section = match.group(1)
            
            # Extract various unit patterns
            # Brigade codes: C[A-Z]{3,4}
            units.extend(re.findall(r'C[A-Z]{3,4}', unit_section))
            
            # Pumper codes: P\d+[A-Z]?
            units.extend(re.findall(r'P\d+[A-Z]?', unit_section))
            
            # Tanker codes: [A-Z]+T\d+
            units.extend(re.findall(r'[A-Z]+T\d+', unit_section))
            
            # Rescue codes: R\d+
            units.extend(re.findall(r'R\d+', unit_section))
            
            # Helicopter codes: HEL\d+
            units.extend(re.findall(r'HEL\d+', unit_section))
            
            # Air codes: AIR[A-Z]+
            units.extend(re.findall(r'AIR[A-Z]+', unit_section))
            
            # Bomber codes: BOM\d+, BDG\d+
            units.extend(re.findall(r'(?:BOM|BDG)\d+', unit_section))
            
            # FGD codes: FGD\d+
            units.extend(re.findall(r'FGD\d+', unit_section))
            
            # Special codes
            for code in ['AFP', 'AFPR', 'AFEM', 'FP']:
                if code in unit_section.split():
                    units.append(code)
        
        # Remove duplicates while preserving order
        return list(dict.fromkeys(units))
    
    def _extract_incident_id(self, text: str) -> Optional[str]:
        """Extract incident ID from CFA alert format.
        
        Pattern: F[YYMMDDNNN]
        Example: "F251204491" (Year 25, Dec 04, incident 491)
        
        The incident ID is a unique identifier for the incident consisting of:
        - Letter 'F' prefix
        - 2-digit year (YY)
        - 2-digit month (MM)
        - 2-digit day (DD)
        - 3-digit incident number (NNN)
        
        Args:
            text: The CFA alert message text to extract incident ID from.
            
        Returns:
            The extracted incident ID string, or None if no incident ID found.
        """
        if not text:
            return None
        
        # Look for pattern: F followed by 9 digits
        match = re.search(r'(F\d{9})', text)
        if match:
            return match.group(1)
        
        return None
    
    def _extract_initial_brigade(self, text: str) -> Optional[str]:
        """Extract initial brigade code after ALERT.
        
        Pattern: ALERT [BRIGADE]
        Example: "ALERT MERB1" -> "MERB1"
        
        The initial brigade is the first unit code that appears immediately after
        the "ALERT" keyword in CFA alert messages. It typically consists of
        uppercase letters followed by a digit (e.g., MERB1, MILD1, SHRT4).
        
        Args:
            text: The CFA alert message text to extract initial brigade from.
            
        Returns:
            The extracted initial brigade code string, or None if no initial brigade found.
        """
        if not text:
            return None
        
        # Look for pattern: ALERT followed by brigade code (alphanumeric)
        # Brigade codes are typically uppercase letters followed by digits (e.g., MERB1, MILD1)
        match = re.match(r'ALERT\s+([A-Z0-9]+)', text)
        if match:
            return match.group(1)
        
        return None
    
    def _extract_safety_notes(self, text: str) -> Optional[str]:
        """Extract safety notes enclosed in asterisks.
        
        Pattern: * [NOTE] *
        Example: "* SAFETY NOTE - HIGH FUEL LOAD *"
        
        Safety notes in CFA alerts are enclosed in asterisks and typically contain
        important safety information for responding units. The asterisks are not
        included in the returned value.
        
        Args:
            text: The CFA alert message text to extract safety notes from.
            
        Returns:
            The extracted safety notes string (without asterisks), or None if no safety notes found.
        """
        if not text:
            return None
        
        # Look for pattern: * [NOTE] *
        # Safety notes are enclosed in asterisks
        match = re.search(r'\*\s*([^*]+?)\s*\*', text)
        if match:
            return match.group(1).strip()
        
        return None
    
    def _resolve_incident_type_description(self, incident_type_code: Optional[str]) -> Optional[List[str]]:
        """Resolve incident type code to full spoken description.
        
        Uses the INCIDENT_TYPE_MAPPING dictionary to convert incident type codes
        to their full spoken descriptions.
        
        Args:
            incident_type_code: The incident type code to resolve (e.g., 'INCI', 'STRU')
            
        Returns:
            List of strings representing the full spoken description, or None if
            the incident type code is None or not found in the mapping.
            
        Examples:
            'INCI' -> ['Incident', 'Response']
            'STRU' -> ['Structure', 'Fire']
            'G&S' -> ['Gas', 'and', 'Service']
            'UNKNOWN' -> None (not in mapping)
        """
        if not incident_type_code:
            return None
        
        return INCIDENT_TYPE_MAPPING.get(incident_type_code)


import logging

logger = logging.getLogger(__name__)


class MessageEnhancer:
    """Enhances pager messages with parsed structured data.
    
    The MessageEnhancer takes pager messages and adds a 'parsed_data' field
    containing structured information extracted from the messageText field.
    It preserves all original message fields and handles errors gracefully.
    
    Only messages with messageType "Emergency" are parsed. Other message types
    are returned unchanged.
    
    This component sits between message extraction and message handling in the
    SignalRListener pipeline, operating transparently to add value without
    disrupting the message flow.
    
    Example:
        parser = CFAMessageParser()
        enhancer = MessageEnhancer(parser)
        
        message = {
            'messageType': 'Emergency',
            'messageText': 'ALERT MERB1 INCIC1 GAS LEAK 4 RAILWAY AV MERBEIN...'
        }
        enhanced = enhancer.enhance(message)
        # enhanced now has a 'parsed_data' field with CFA-specific fields
    
    Attributes:
        parser: The MessageParser instance used to parse messageText
    """
    
    def __init__(self, parser: MessageParser):
        """Initialize enhancer with a parser.
        
        Args:
            parser: MessageParser implementation to use for parsing messageText.
                   Must implement the parse(message_text: str) -> ParsedData method.
        """
        self.parser = parser
    
    def enhance(self, message: dict) -> dict:
        """Enhance a pager message with parsed data.
        
        Only parses messages with messageType "Emergency". Other message types
        are returned unchanged.
        
        Extracts the messageText field from the message, parses it using the
        configured parser, and adds a 'parsed_data' field to the message dictionary.
        All original message fields are preserved.
        
        Error handling:
        - If parsing raises an exception, logs a warning and returns the original
          message unchanged
        - If messageText is missing or empty, adds parsed_data with empty/None values
        - Parser exceptions never propagate to the caller
        
        Args:
            message: Pager message dictionary. Should contain 'messageType' and
                    'messageText' fields, but will handle gracefully if missing.
            
        Returns:
            Enhanced message dictionary with 'parsed_data' field added (for Emergency
            messages) or original message unchanged (for other message types).
            The parsed_data field contains a dictionary with all CFA-specific fields:
            address, cross_streets, map_reference, coordinates, units,
            incident_type_code, incident_description, incident_id, initial_brigade,
            and safety_notes.
            If parsing fails, returns the original message unchanged.
            
        Note:
            The original message is never modified. A copy is created with the
            parsed_data field added.
        """
        try:
            # Only parse Emergency type messages
            message_type = message.get('messageType', '')
            if message_type != 'Emergency':
                return message
            
            # Extract messageText from message, default to empty string if missing
            message_text = message.get('messageText', '')
            
            # Parse the messageText to extract structured data
            parsed_data = self.parser.parse(message_text)
            
            # Create enhanced message with parsed_data field
            # Use copy() to preserve all original fields
            enhanced = message.copy()
            enhanced['parsed_data'] = {
                'address': parsed_data.address,
                'cross_streets': parsed_data.cross_streets,
                'map_reference': parsed_data.map_reference,
                'coordinates': parsed_data.coordinates,
                'units': parsed_data.units,
                'incident_type_code': parsed_data.incident_type_code,
                'response_code': parsed_data.response_code,
                'incident_type_description': parsed_data.incident_type_description,
                'incident_description': parsed_data.incident_description,
                'incident_id': parsed_data.incident_id,
                'initial_brigade': parsed_data.initial_brigade,
                'safety_notes': parsed_data.safety_notes
            }
            
            return enhanced
            
        except Exception as e:
            # Log error and return original message unchanged
            # This ensures parsing errors never disrupt message flow
            logger.warning(f"Failed to parse message: {e}")
            return message
