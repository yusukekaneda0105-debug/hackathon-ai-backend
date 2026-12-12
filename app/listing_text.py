from typing import Annotated

from pydantic import Field

Title = Annotated[str, Field(min_length=1, max_length=120)]
Description = Annotated[str, Field(min_length=1, max_length=4000)]
