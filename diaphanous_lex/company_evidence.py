"""Validate dated public company evidence without name-based person matches."""

from datetime import date
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator


class CompanyEvidence(BaseModel):
    """Reviewed headcount and public executive identifiers for one company."""

    model_config = ConfigDict(extra="forbid")
    siren: str = Field(pattern=r"^[0-9]{9}$")
    valid_from: date
    valid_until: date
    source_url: HttpUrl
    headcount_max: Annotated[int, Field(strict=True, ge=0)] | None = None
    executive_refs: list[HttpUrl] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_evidence(self) -> Self:
        """Require dated evidence and secure official source identifiers.

        Returns:
            The validated evidence.

        Raises:
            ValueError: Evidence dates, content, or source URLs are invalid.
        """
        hosts = ("inpi.fr", "annuaire-entreprises.data.gouv.fr", "hatvp.fr", "assemblee-nationale.fr")
        if (
            self.valid_until < self.valid_from
            or (self.headcount_max is None and not self.executive_refs)
            or any(
                url.scheme != "https"
                or url.username is not None
                or url.password is not None
                or not any(url.host == host or (url.host or "").endswith("." + host) for host in hosts)
                for url in [self.source_url, *self.executive_refs]
            )
        ):
            raise ValueError("Invalid dated company evidence")
        return self
