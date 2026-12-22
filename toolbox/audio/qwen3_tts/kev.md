Input. A state (text, or a JSON object or array rendered as labelled text) and any number of named questions, each of one of three types:

Type	Options	Output
choice	1–255 named options, each with an optional description	a probability per option, the most likely option and a confidence
score	1–255 ordered levels	a probability per level and the expected level index
noul	yes / no, with optional descriptions	the probability of yes
Each question is answered as its own row that continues from the shared state, so questions cannot influence one another; the state is computed once and cached.