/* Synthetic baseline. Set DQ_EXPORT to a writable CSV path in a UTF-8 SAS session. */
data work.dq_demo;
  input id age;
  datalines;
1 18
2 44
3 56
4 65
;
run;

proc export data=work.dq_demo outfile="%sysget(DQ_EXPORT)"
  dbms=csv replace;
  putnames=yes;
run;
