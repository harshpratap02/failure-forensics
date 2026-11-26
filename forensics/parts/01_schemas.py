from typing import List, Literal

from pydantic import BaseModel, Field

DocType = Literal["contract", "invoice", "report", "correspondence", "other"]
Confidence = Literal[1, 2, 3, 4, 5]


class IntakeInput(BaseModel):
    doc_id: str
    raw_text: str


class IntakeOutput(BaseModel):
    doc_id: str
    text: str
    word_count: int
    char_count: int


class Entity(BaseModel):
    text: str = Field(description="The entity exactly as written in the document")
    type: Literal["person", "organization", "date", "amount", "key_term"]
    context: str = Field(description="Short verbatim snippet from the document where the entity appears")


class ExtractionInput(BaseModel):
    doc: IntakeOutput


class ExtractionOutput(BaseModel):
    entities: List[Entity]
    confidence: Confidence = Field(description="1 is very unsure, 5 is very sure the extraction is complete and correct")
    confidence_reason: str


class ClassificationInput(BaseModel):
    doc: IntakeOutput
    entities: List[Entity]


class ClassificationOutput(BaseModel):
    doc_type: DocType
    runner_up_type: DocType = Field(description="The second most likely type")
    rationale: str
    confidence: Confidence
    confidence_reason: str


class SummaryField(BaseModel):
    name: str
    value: str


class SummarizationInput(BaseModel):
    doc: IntakeOutput
    entities: List[Entity]
    doc_type: DocType


class SummarizationOutput(BaseModel):
    title: str
    summary: str
    key_fields: List[SummaryField]
    confidence: Confidence
    confidence_reason: str


class PipelineResult(BaseModel):
    doc_id: str
    entities: List[Entity]
    doc_type: DocType
    summary: SummarizationOutput
